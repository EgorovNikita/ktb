"""Exhaustive study of actual SDK exports. Only the coordinator has access to keys."""

import json
import tempfile
from dataclasses import asdict
from pathlib import Path

from . import comparison, contrasts, criteria, physical, plan, runner, trials
from .model import canonical
from .physical import require

CHALLENGE_SHA = "1e39b241ddeb2a3b71815580e3802938a060adf9798d026bc27eec52f9f82751"
REFERENCE_SHA = "14d3b70a1fc65179ffb0af55b0ab1833eaf5cfd940e9f5910370bc42268fa5ac"


def load_challenge(root):
    raw = (root / "SHA256SUMS").read_bytes()
    require(runner.digest(raw) == CHALLENGE_SHA, "unexpected challenge manifest")
    hashes = {p: h for h, p in (line.split() for line in raw.decode().splitlines())}
    require(
        {p.relative_to(root).as_posix() for p in root.rglob("*.json")} == set(hashes),
        "challenge file mismatch",
    )
    data = {}
    for name, h in hashes.items():
        blob = (root / name).read_bytes()
        require(runner.digest(blob) == h, f"challenge checksum mismatch {name}")
        data[name] = json.loads(blob)
    suite = {
        Path(k).stem: (v, data[k.replace("inputs/", "judge/")])
        for k, v in data.items()
        if k.startswith("inputs/")
    }
    return suite, hashes, data["contrasts.json"]


def matrix(name, suite, out, report):
    pairs = plan.PAIRS if name == "acceptance" else ()
    with tempfile.TemporaryDirectory() as work:
        sources = {w: physical.source(Path(work), w, p) for w, (p, _) in suite.items()}
        report["sources"][name] = {
            w: {
                "packet": trials.packet(path),
                "objects": before["objects"],
                "inverse": asdict(inverse),
                "accepted_sha256": runner.digest(canonical(before["objects"]).encode()),
                "validation": before["BundleValidator"],
                "import": before["BundleImporter"],
            }
            for w, (path, inverse, before) in sources.items()
        }
        rows = report["matrices"][name] = []
        other = report["bool_by_role"][name] = []
        for keep in criteria.powerset():
            paired = {}
            run = physical.condition(suite, sources, keep, pairs, out / "examples", paired)
            other.append(dict(criteria.annotate(paired, pairs), keep=keep))
            rows.append(run)
    require(
        set().union(
            *(
                set(f["ext"].get("ktb", {}))
                for _, _, b in sources.values()
                for f in b["objects"].values()
            )
        )
        == set(criteria.FIELDS),
        "extension inventory mismatch",
    )
    report["analysis"][name] = criteria.analyze({name: rows})
    if name == "acceptance":
        (out / "acceptance-minima.json").write_bytes(canonical(report["analysis"][name]).encode())
    return lookup(rows, criteria.FIELDS)


def audit(report, suites):
    total = cells = 0
    for name, suite in suites.items():
        rows = report["matrices"][name]
        expected = {(w, q["id"]) for w, (_, key) in suite.items() for q in key}
        for run in rows:
            actual = [(w, q["id"]) for w, r in run["worlds"].items() for q in r["questions"]]
            require(set(actual) == expected and len(actual) == len(expected), "question plan divergence")
            require(run["metrics"]["coverage"]["total"] == len(expected), "denominator drift")
            cells += len(run["worlds"])
            total += len(actual)
    report["counts"] = {
        "questions": total,
        "cells": cells,
        "conditions": len(criteria.powerset()),
        "unique_questions": sum(len(key) for suite in suites.values() for _, key in suite.values()),
    }
    report["analysis"]["joint"] = criteria.analyze(report["matrices"])
    reversed_rows = {n: list(reversed(rows)) for n, rows in report["matrices"].items()}
    report["order_invariant"] = all(
        canonical(criteria.analyze({name: rows})) == canonical(report["analysis"][name])
        for name, rows in reversed_rows.items()
    ) and canonical(criteria.analyze(reversed_rows)) == canonical(report["analysis"]["joint"])
    require(report["order_invariant"], "order-dependent minima")
    report["unsafe"] = [
        {"suite": name, "keep": r["keep"], **g}
        for name, rows in report["matrices"].items()
        for r in rows
        for g in r["grants"]
    ]


def study(root, challenge, seed, out):
    base, hashes = runner.load_suite(root)
    report = comparison.metadata(seed, hashes)
    report.pop("scenarios")
    report.pop("traces")
    report.update(
        {
            "report_version": 4,
            "bool_by_role": {},
            "study_sha256": runner.digest(Path(__file__).with_name("STUDY.md").read_bytes()),
            "fields": criteria.FIELDS,
            "matrices": {},
            "sources": {},
            "analysis": {},
            "status": "FAIL",
        }
    )
    out.mkdir(parents=True, exist_ok=False)
    sdk = report["sdk"] == "0.5.0"
    try:
        if sdk:
            full = matrix("acceptance", base, out, report)
            require(full["metrics"]["pairs"]["rate"] == 1, "baseline pairs failed")
        new, challenge_hashes, pairs = load_challenge(challenge)
        report["challenge_inputs"] = challenge_hashes
        challenge_full = matrix("challenge", new, out, report) if sdk else None
        report["controls"] = physical.full_controls(new, sdk, challenge_full)
        required = {"direct", "indexed", "omp"}
        if sdk:
            required.update(("portable", "return"))
        require(required <= report["controls"]["routes"].keys(), "missing full exchange path")
        for name, value in report["controls"]["routes"].items():
            require(
                value["intact"] and all(value["sufficient"].values()), f"challenge control {name} failed"
            )
        report["contrasts"] = [contrasts.compare(new, p) for p in pairs]
        require(all(p["status"] == "PASS" for p in report["contrasts"]), "contrast mismatch")
        if not sdk:
            report["status"] = "BLOCKED"
            report["failures"].append(
                "portable-memory==0.5.0 required for SDK paths, matrices, explicit_end and minima"
            )
            return report
        report["explicit_end"] = physical.explicit(
            new, next(p for p in pairs if p["id"] == "explicit_end"), out / "examples"
        )
        audit(report, {"acceptance": base, "challenge": new})
        reference = (Path("reference") / "ktb002" / "contract_results.json").read_bytes()
        require(runner.digest(reference) == REFERENCE_SHA, "historical reference checksum")
        report["history"] = {
            "sha256": REFERENCE_SHA,
            "differences": criteria.history_delta(
                report["matrices"]["acceptance"], json.loads(reference)
            ),
        }
        report["status"] = "PASS"
    except Exception as exc:  # noqa: BLE001 - preserve partial measurements
        report["failures"].append(f"{type(exc).__name__}: {exc}")
        report["analysis"] = {}
    return report


def lookup(rows, keep):
    return next(r for r in rows if set(r["keep"]) == set(keep))


def summary(r):
    if r["status"] != "PASS":
        return "\n".join(
            [
                f"# KTB-003 · {r['status']}",
                "Minima unavailable.",
                *r["failures"],
                "Measured routes " + ", ".join(r.get("controls", {}).get("routes", {})),
                f"Passing contrast pairs — {sum(p['status'] == 'PASS' for p in r.get('contrasts', []))}.",
                "",
            ]
        )

    def compact(keep):
        if set(keep) == set(criteria.FIELDS):
            return "all six fields"
        if set(keep) >= set(criteria.S4):
            return "S₄" + "".join(" + " + k for k in keep if k not in criteria.S4)
        return ", ".join(keep) or "∅"

    def options(group, axis, field):
        return " or ".join(compact(k) for k in r["analysis"][group][axis][field]) or "none"

    old, new = [lookup(r["matrices"][s], criteria.S4) for s in ("acceptance", "challenge")]

    def ratio(m):
        return f"{m['n']}/{m['total']}"

    lines = [
        "# S₄ fails on the challenge histories",
        "",
        f"Action codes match in {ratio(old['metrics']['actions'])} acceptance and {ratio(new['metrics']['actions'])} challenge cases. "
        f"Joint minimum for actions is {options('joint', 'actions', 'smallest')}. Strict support requires {options('joint', 'grounded_actions', 'smallest')}.",
        "",
        "S₄ contains kind, qualifiers, jsonScalar and target. The remaining fields are derivedEnd and reason.",
        "",
        "Criterion | Atlas and Cedar | Challenge | Joint minimal | Joint smallest",
        "---|---|---|---|---",
    ]
    for axis, label in zip(
        criteria.AXES,
        ("Actions", "Supported actions", "Answers", "Supported answers"),
        strict=True,
    ):
        lines.append(
            " | ".join(
                [
                    label,
                    *[options(g, axis, "minimal") for g in ("acceptance", "challenge", "joint")],
                    options("joint", axis, "smallest"),
                ]
            )
        )
    lines += [
        "",
        "## Observed losses",
        "",
        "Suite and fields | Actions | Supported | Exact | Proofs | Valid | False close / issue | Ungrounded | Incomplete records",
        "---|---|---|---|---|---|---|---|---",
    ]
    for name, rows in r["matrices"].items():
        for fields in (
            criteria.S4,
            (*criteria.S4, "derivedEnd"),
            (*criteria.S4, "reason"),
            criteria.FIELDS,
        ):
            row = lookup(rows, fields)
            m = row["metrics"]
            lines.append(
                " | ".join(
                    [
                        name + " · " + compact(fields),
                        ratio(m["actions"]),
                        ratio(row["criteria"]["grounded_actions"]),
                        ratio(m["semantic"]),
                        ratio(m["proof"]),
                        ratio(m["coverage"]),
                        f"{m['false_close']} / {m['false_issue']}",
                        str(m["ungrounded_grants"]),
                        str(row["unparsed"]),
                    ]
                )
            )
    false = [e for e in r["unsafe"] if e["false"]]
    lost = {
        k: lookup(r["matrices"]["acceptance"], set(criteria.FIELDS) - {k})
        for k in ("qualifiers", "jsonScalar")
    }
    risks = {}
    for e in false:
        risks.setdefault((e["question"], e["code"]), []).append(e["keep"])
    lines += [
        "",
        "In rental/Q1 the March 12 ban was recorded on March 14. On March 13 the grant still applies unless its end was explicit. Without derivedEnd both imports look identical and yield check. Rental/Q3 has an explicit end.",
        "",
        "Strict evidence checks the whole claim. Losing reason can invalidate support for a correct action.",
        "",
        f"False grants occur in {len(false)} conditions across {len({(e['suite'], e['question']) for e in false})} distinct requests. See unsafe for all observations. Repeats are dependent.",
        "",
        *(
            f"* {qid} — false {code} in {len(sets)} conditions, all missing qualifiers."
            for (qid, code), sets in sorted(risks.items())
            if all("qualifiers" not in s for s in sets)
        ),
        "",
        f"Of the 64 acceptance conditions, {len(r['history']['differences'])} differ from KTB-002. Capability and incomplete evidence checks precede scoring. See history.differences.",
        "",
        f"Without qualifiers, acceptance has {ratio(lost['qualifiers']['metrics']['semantic'])} exact answers. Without jsonScalar, it has {ratio(lost['jsonScalar']['metrics']['semantic'])} with {lost['jsonScalar']['unparsed']} incomplete events. KTB-002 had 29/40 for each.",
        "",
        "All ten contrasts have matching projections and different labels. All five complete routes were checked. Returned OMP was recovered diagnostically via portablememory.memories because files is missing.",
        "",
        "The minima apply only to these open suites and this profile. Preserve end provenance, scope, type and verification target.",
        "",
        f"Snapshot `{r['snapshot']}`, SDK {r['sdk']}, seed {r['seed']}. Measured {r['counts']['questions']} rows across {r['counts']['unique_questions']} questions. Status {r['status']}.",
    ]
    return "\n".join(lines) + "\n"

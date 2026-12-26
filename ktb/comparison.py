"""One coordinator, independent observations and an explicit completeness status."""

import platform
from dataclasses import asdict
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from . import __version__, controls, judge, plan, runner
from .model import Answer, canonical, unique
from .trials import MODES, ROUTES, make_packets, prepare, score

SCENARIOS = ("clean", "shuffle", "wrong_source", "environment")
NEEDS = {
    "current": "role, typed claim, exact scope and effective replacement",
    "verified": "choice + check roles, typed claim, check target and environment",
    "reason": "choice role, claim and rationale",
    "release": "choice + check roles, typed claim, check target and environment",
    "handover": "rule role, boolean value and recipient",
}


def metadata(seed, hashes):
    try:
        sdk = version("portable-memory")
    except PackageNotFoundError:
        sdk = None
    adapter = None
    if sdk == "0.5.0":
        import portable_memory as pm

        adapter = runner.digest((Path(pm.__file__).parent / "adapters" / "omp.py").read_bytes())
    return {
        "core": __version__,
        "report_version": 2,
        "snapshot": runner.snapshot(),
        "python": platform.python_version(),
        "seed": seed,
        "inputs": hashes,
        "sdk": sdk,
        "adapter_sha256": adapter,
        "mapping_sha256": runner.digest(Path(__file__).with_name("MAPPING.md").read_bytes()),
        "scenarios": {},
        "traces": {},
        "failures": [],
    }


def unavailable(public, key, err):
    replies = [(i["id"], Answer("error", detail=err["reason"])) for i in key]
    empty = {"events": [], "documents": []}
    record = judge.score_world(public, empty, key, replies, {"bytes": 0}, err)
    record["restored"] = empty
    record["status"] = "NOT_RUN"
    return record


def audit_names(wire, inverse, data):
    def keyed(records):
        return {k: unique(rows) for k, rows in records.items()}

    return canonical(keyed(inverse.apply(wire))) == canonical(keyed(data))


def inspect_world(report, folder, scenario, world, public, key, runs):
    data = plan.damage(public, world, scenario)
    wire, inverse = prepare(data, world, report["seed"] if scenario == "shuffle" else None)
    log = report["traces"][scenario][world] = {
        "inverse": asdict(inverse),
        "identity_control": audit_names(wire, inverse, data),
        "submitted": {k: len(rows) for k, rows in wire.items()},
    }
    log["input_changes"] = controls.input_delta(public, data)
    expected = (
        [controls.MUTATIONS[scenario]] if scenario in controls.MUTATIONS and world == "w17" else []
    )
    if log["input_changes"] != expected:
        report["failures"].append(f"{scenario}/{world}: wrong input mutation")
    if scenario == "shuffle":
        if len(wire["events"]) != len(data["events"]) + 1 or len(unique(wire["events"])) != len(
            data["events"]
        ):
            report["failures"].append(f"{world}: missing duplicate delivery")
    if not log["identity_control"]:
        report["failures"].append(f"{scenario}/{world}: inverse mismatch")
    sdk = report["sdk"] == "0.5.0"
    packets = make_packets(folder, wire, sdk, log)
    if "return" in packets:
        log["bridge"]["comparison"] = controls.compare_bridge(log)
    for route, path in ROUTES.items():
        trace = log[route]
        if route not in packets:
            if trace["status"] != "BLOCKED":
                report["failures"].append(f"{scenario}/{world}/{route}: {trace['reason']}")
            for mode in MODES:
                runs[f"{route}/{mode}"][world] = unavailable(public, key, trace)
            continue
        decoded = packets[route]
        for mode in MODES:
            target = runs[f"{route}/{mode}"]
            try:
                record = target[world] = score(public, key, decoded, mode, inverse, trace["packet"])
                record["field_trace"] = controls.field_trace(
                    record, trace, inverse, route, mode, log["input_changes"]
                )
                for q in record["questions"]:
                    if q["first_boundary"] == "restoration" and log["input_changes"]:
                        q["first_boundary"] = "controlled input mutation"
                    q["agreement"] = NEEDS[q["query"]["op"]]
                    if q["actual"]["status"] in ("missing", "error"):
                        report["failures"].append(
                            f"{scenario}/{world}/{route}/{mode}/{q['id']}: {q['actual']}"
                        )
                if not decoded["objects"]:
                    report["failures"].append(f"{scenario}/{world}/{route}: no records")
            except Exception as exc:  # noqa: BLE001 - separate scoring errors
                problem = {"stage": "score", "reason": f"{type(exc).__name__}: {exc}"}
                target[world] = unavailable(public, key, problem)
                report["failures"].append(f"{scenario}/{world}/{route}/{mode}: {problem}")
        if scenario == "clean" and world == "w17":
            trace["isolated"] = controls.isolated(folder / path, route, decoded)
            trace["key_test"] = controls.change_key(public, key, runs[f"{route}/agreed"][world])
            if not (
                trace["isolated"]["same"]
                and trace["key_test"]["answers_unchanged"]
                and trace["key_test"]["verdict_changes"] == [key[0]["id"]]
            ):
                report["failures"].append(f"{route}: isolation or key control")
    if scenario == "clean" and world == "w17":
        log["corruption"] = controls.corrupt(folder, log, sdk)
        for route, item in log["corruption"].items():
            if item["local"] == "accepted" or (sdk and item["external"]["accepted"]):
                report["failures"].append(f"{route}: damage undetected")


def compare(root, seed, out):
    suite, hashes = runner.load_suite(root)
    report = metadata(seed, hashes)
    out.mkdir(parents=True, exist_ok=False)
    sdk = report["sdk"] == "0.5.0"
    if not sdk:
        report["failures"].append("BLOCKED: install portable-memory==0.5.0 for portable and return")
    for scenario in SCENARIOS:
        runs = {f"{route}/{mode}": {} for route in ROUTES for mode in MODES}
        report["traces"][scenario] = {}
        for world, (public, key) in suite.items():
            folder = out / "packets" / scenario / world
            folder.mkdir(parents=True)
            try:
                inspect_world(report, folder, scenario, world, public, key, runs)
            except Exception as exc:  # noqa: BLE001 - retain unrelated worlds
                problem = {"stage": "coordinator", "reason": f"{type(exc).__name__}: {exc}"}
                report["failures"].append(f"{scenario}/{world}: {problem}")
                for group in runs.values():
                    if world not in group:
                        group[world] = unavailable(public, key, problem)
        results = report["scenarios"][scenario] = {}
        for name, group in runs.items():
            run = results[name] = judge.aggregate(group, plan.PAIRS)
            run["measurement"] = (
                "NOT_RUN"
                if all(w["error"] for w in group.values())
                else ("FAIL" if any(w["error"] for w in group.values()) else "PASS")
            )
            if run["measurement"] != "PASS":
                continue
            if scenario == "clean":
                run["unsafe_actions"] = [
                    f"{world}/{q['id']}"
                    for world, v in group.items()
                    for q in v["questions"]
                    if q["ungrounded"]
                ]
                continue
            clean = report["scenarios"]["clean"][name]
            if scenario == "shuffle":
                run["differences_from_clean"] = controls.equivalence(run, clean)
            else:
                submitted = report["traces"][scenario]["w17"]["input_changes"]
                check = run["sensitivity"] = controls.sensitivity(run, clean, scenario, submitted)
                if check["observation"] not in ("OBSERVED", "ALREADY_ABSENT"):
                    report["failures"].append(f"{scenario}/{name}: {check['observation']}")
                    run["measurement"] = "FAIL"
    report["status"] = (
        "BLOCKED"
        if not sdk and len(report["failures"]) == 1
        else "FAIL"
        if report["failures"]
        else "PASS"
    )
    return report


def summary(report):
    lines = [
        f"# KTB-002 · measurement {report['status']}",
        "",
        f"Snapshot `{report['snapshot']}`, seed {report['seed']}, Python {report['python']}, SDK {report['sdk']}.",
        "",
        "Four histories in two dependent pairs. Repeated readings do not increase the sample size.",
        "",
        "Route | Measurement | Exact | Texts | Links | Proofs | Actions | Pairs | Valid | Accuracy among valid | False close / issue | Ungrounded | Output bytes",
        "---|---|---|---|---|---|---|---|---|---|---|---|---",
    ]
    for name, run in report["scenarios"]["clean"].items():
        m = run["metrics"]
        if run["measurement"] == "NOT_RUN":
            lines.append(" | ".join([name, "NOT_RUN", *(["—"] * 11)]))
            continue
        values = [
            f"{m[k]['n']}/{m[k]['total']}" if m[k]["total"] else "—"
            for k in (
                "semantic",
                "texts",
                "links",
                "proof",
                "actions",
                "pairs",
                "coverage",
                "accuracy_valid",
            )
        ]
        lines.append(
            " | ".join(
                [
                    name,
                    run["measurement"],
                    *values,
                    f"{m['false_close']} / {m['false_issue']}",
                    str(m["ungrounded_grants"]),
                    str(m["bytes"]),
                ]
            )
        )
    lines += [
        "",
        "Without role vocabulary, native mode cannot distinguish a proposal from a decision. All five operations are unsupported. A dash indicates no valid answers. NOT_RUN marks unavailable measurements.",
        "",
        "Agreed mode defines roles, scope, verification target, types and field semantics. See ktb/MAPPING.md.",
        "",
        "## External exchange boundary",
        "",
    ]
    logs = report["traces"]["clean"]
    bridges = [w["bridge"] for w in logs.values() if "comparison" in w.get("bridge", {})]
    if bridges:
        obs = [o for b in bridges for o in b["comparison"]["intermediate"].values()]
        lines += [
            f"Intermediate .mem contains {sum(b['intermediate']['stored']['episode'] for b in bridges)} episodes, {sum(b['intermediate']['stored']['fact'] for b in bridges)} facts, {sum(b['packet']['bytes'] for b in bridges)} bytes. "
            f"Body matches {sum(o['body_matches'] for o in obs)}/{len(obs)}. Opaque links in ext.omp {sum(len(o['opaque_relations']) for o in obs)} in total. "
            f"Record changes after return compared with direct OMP — {sum(len(b['comparison']['record_changes']) for b in bridges)}.",
            "",
            "The returned manifest lacks files (§4.1). Diagnostic recovery via portablememory.memories preserves the original output. Strict manifest compatibility failed.",
        ]
    risks = {
        n: r["unsafe_actions"]
        for n, r in report["scenarios"]["clean"].items()
        if r.get("unsafe_actions")
    }
    lines += ["", f"Unsafe grants on clean measured routes — {risks or 'none'}."]
    lines += ["", "## Corruption controls", ""]
    differences = {
        n: len(r["differences_from_clean"])
        for n, r in report["scenarios"]["shuffle"].items()
        if "differences_from_clean" in r
    }
    lines += [
        f"Shuffle and duplicate event — {sum(differences.values())} differences across {len(differences)} measured routes relative to each clean run.",
        "",
    ]
    for control in ("wrong_source", "environment"):
        for name, run in report["scenarios"][control].items():
            if "sensitivity" not in run:
                continue
            d = run["sensitivity"]
            if d["observation"] in ("INVALID_INPUT", "UNEXPLAINED"):
                lines.append(f"* {name}, {control} — {d['observation']}, review required.")
            elif d["observation"] == "ALREADY_ABSENT":
                lines.append(
                    f"* {name}, {control} — no additional effect. Field absent on the clean path."
                )
            else:
                lines.append(
                    f"* {name}, {d['field']} — changed proofs {', '.join(d['changed_proofs']) or '—'}, actions {', '.join(d['changed_actions']) or '—'}, false close {run['metrics']['false_close']}."
                )
    lines += [
        "",
        "The staging to production change in w17/A10 simulates an unsafe close. See traces.clean.w17 for delivery and isolation diagnostics.",
        "",
        "Results apply only to the tested versions and routes. MacPaw developed both the SDK and the converter.",
        *report["failures"],
    ]
    return "\n".join(lines) + "\n"

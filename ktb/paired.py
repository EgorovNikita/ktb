"""Validate study reuse and recount all axes, including empty evidence."""

import json
from collections import Counter
from copy import deepcopy
from pathlib import Path

from . import comparison, criteria, judge, receiver, runner, study, trials
from .boundary import strict
from .model import Answer, canonical
from .physical import require


def condition(run, suite):
    require(set(run["worlds"]) == suite.keys(), "world inventory")
    for w, (public, key) in suite.items():
        g = run["worlds"][w]
        require(not g["error"] and not g["unexpected"], "world error")
        require(len(g["questions"]) == len(key), "question count")
        for q, item in zip(g["questions"], key, strict=True):
            for field in ("id", "expected", "query"):
                require(canonical(q[field]) == canonical(item[field]), "missing or changed label")
            actual = q["actual"]
            require(
                set(actual) == {"status", "value", "events", "sources", "detail"}
                and actual["status"] in ("known", "unknown", "conflict", "unsupported"),
                "answer shape",
            )
            for k, group in (("sources", "documents"), ("events", "events")):
                ids = actual[k]
                require(
                    len(set(ids)) == len(ids) and set(ids) <= {e["key"] for e in public[group]},
                    "unknown or duplicate evidence",
                )
            if q["proof"]:
                events = {e["key"]: e for e in public["events"]}
                require(
                    {source for k in actual["events"] for source in events[k]["sources"]}
                    == set(actual["sources"])
                    and judge.supports(Answer(**actual), item["query"], events),
                    "invalid proof trace",
                )
            exact = actual["status"] == item["expected"]["status"] and canonical(
                actual["value"]
            ) == canonical(item["expected"]["value"])
            require(
                exact is q["semantic"]
                and (not q["proof"] or set(actual["sources"]) == set(item["expected"]["sources"])),
                "wrong exactness or proof",
            )
            require(
                q["criteria"] == criteria.criteria(q)
                and not q.get("rejected")
                and q["actual"]["status"] not in ("missing", "error"),
                "submission drift",
            )
    rows = [q for g in run["worlds"].values() for q in g["questions"]]
    result = {k: criteria.score_axis(rows, k) for k in criteria.AXES}
    require(
        result == run["criteria"]
        and run["sufficient"] == {k: v["rate"] == 1 for k, v in result.items()},
        "criterion drift",
    )
    return rows


def recount(matrix, suites, stock):
    require(matrix.keys() == suites.keys(), "suite inventory")
    analysis = {}
    losses = []
    totals = {}
    for name, suite in suites.items():
        series = matrix[name]
        analysis[name] = criteria.analyze({name: series})
        counts = Counter()
        for run in series:
            rows = condition(run, suite)
            original = study.lookup(stock[name], run["keep"])
            for w, g in run["worlds"].items():
                packet = original["worlds"][w]["packet"]
                require(
                    g["packet"]["accepted_sha256"] == packet["accepted_sha256"]
                    and packet["exact_projection"]
                    and packet["validation"]["ok"],
                    "accepted input drift",
                )
                for q in g["questions"]:
                    if q["grant"] and (q["ungrounded"] or not q["semantic"]):
                        losses.append(
                            {
                                "question": w + "/" + q["id"],
                                "keep": run["keep"],
                                "false": not q["semantic"],
                                "unsupported": q["ungrounded"],
                            }
                        )
            metrics = judge.metrics(rows)
            for k in (
                "false_value_as_unknown",
                "prohibition_as_unknown",
                "unsupported",
                "abstentions",
                "deny_as_check",
                "missed_conflict",
                "ungrounded_grants",
            ):
                require(metrics[k] == run["metrics"][k], "metric drift")
                counts[k] += metrics[k]
            counts["questions"] += len(rows)
            counts["actions"] += metrics["actions"]["total"]
            counts["unknown"] += sum(q["actual"]["status"] == "unknown" for q in rows)
        totals[name] = counts
    analysis["joint"] = criteria.analyze(matrix)
    false = [r for r in losses if r["false"]]
    return {
        "analysis": analysis,
        "totals": totals,
        "unsafe": losses,
        "false_by_request": Counter(r["question"] for r in false),
        "all_false_missing_scope": all("qualifiers" not in r["keep"] for r in false),
    }


def projections(report, suites):
    """Reconstruct every projected digest independently from the accepted source."""
    for name, suite in suites.items():
        for w in suite:
            src = report["sources"][name][w]
            require(
                runner.digest(canonical(src["objects"]).encode()) == src["accepted_sha256"],
                "source object drift",
            )
            public, key = suite[w]
            _, inverse = trials.prepare(public, w)
            source_view = inverse.apply(receiver.decode(src["objects"], "stock"))
            require(
                not any(judge.compare(public, source_view)[0].values()), "source does not match fixture"
            )
            for run in report["matrices"][name]:
                objects = deepcopy(src["objects"])
                for obj in objects.values():
                    ext = obj["ext"]
                    if "ktb" in ext:
                        ext["ktb"] = {k: v for k, v in ext["ktb"].items() if k in run["keep"]}
                packet = run["worlds"][w]["packet"]
                require(
                    runner.digest(canonical(objects).encode()) == packet["accepted_sha256"],
                    "projection digest mismatch",
                )
                for policy, lane in (("stock", "matrices"), ("bool_by_role", "bool_by_role")):
                    view = inverse.apply(receiver.decode(deepcopy(objects), policy))
                    g = study.lookup(report[lane][name], run["keep"])["worlds"][w]
                    replies = [(q["id"], Answer(**q["actual"])) for q in g["questions"]]
                    rescored = judge.score_world(public, view, key, replies, {})
                    for q, actual in zip(rescored["questions"], g["questions"], strict=True):
                        for field in q.keys() - {"first_boundary"}:
                            require(
                                canonical(q[field]) == canonical(actual[field]),
                                "regrading drift " + field,
                            )


def check(report, seed):
    base, hashes = runner.load_suite(Path("acceptance"))
    new, other, _ = study.load_challenge(Path("challenge"))
    current = comparison.metadata(seed, hashes)
    for k in ("snapshot", "core", "python", "sdk", "seed", "inputs", "mapping_sha256", "adapter_sha256"):
        require(canonical(current[k]) == canonical(report[k]), "study mismatch " + k)
    require(
        report["status"] == "PASS"
        and not report["failures"]
        and report["report_version"] == 4
        and report["challenge_inputs"] == other
        and tuple(report["fields"]) == criteria.FIELDS
        and report["study_sha256"] == runner.digest(Path("ktb/STUDY.md").read_bytes()),
        "incomplete or incompatible study",
    )
    suites = {"acceptance": base, "challenge": new}
    projections(report, suites)
    stock = report["matrices"]
    result = {
        name: recount(report[key], suites, stock)
        for name, key in (("stock", "matrices"), ("bool_by_role", "bool_by_role"))
    }
    require(
        canonical(result["stock"]["analysis"]) == canonical(report["analysis"]), "stock minima drift"
    )
    require(
        report["counts"] == {"cells": 640, "conditions": 64, "questions": 4480, "unique_questions": 70},
        "study count drift",
    )
    return result


def read(path, seed):
    blob = path.read_bytes()
    require(
        runner.digest(blob) == path.with_suffix(".sha256").read_text(encoding="ascii").strip(),
        "study checksum mismatch",
    )
    result = check(json.loads(blob, object_pairs_hook=strict), seed)
    return {
        "readers": result,
        "study_sha256": runner.digest(blob),
        "imports": 640,
        "outputs": 8960,
        "questions": 70,
        "actions": 18,
    }

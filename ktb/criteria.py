"""Exhaustive analysis of finite sets. No monotonicity assumption."""

from itertools import combinations

from . import judge
from .model import canonical

FIELDS = ("kind", "qualifiers", "jsonScalar", "target", "derivedEnd", "reason")
S4 = FIELDS[:4]
AXES = ("actions", "grounded_actions", "answers", "proved_answers")


def powerset(fields=FIELDS):
    return [s for n in range(len(fields) + 1) for s in combinations(fields, n)]


def minima(fields, conditions):
    """conditions is a sequence, never a dict that might silently hide a duplicate."""
    allowed = powerset(fields)
    seen = {}
    for keep, success in conditions:
        key = frozenset(keep)
        if key in seen or len(keep) != len(key) or type(success) is not bool:
            raise ValueError(f"duplicate or invalid condition {keep}")
        seen[key] = success
    if set(seen) != set(map(frozenset, allowed)):
        raise ValueError("incomplete powerset")
    sufficient = [s for s in allowed if seen[frozenset(s)]]
    minimal = [s for s in sufficient if not any(set(t) < set(s) for t in sufficient)]
    return {
        "sufficient": sufficient,
        "minimal": minimal,
        "smallest": [s for s in minimal if len(s) == len(minimal[0])],
        "reason": None if minimal else "no sufficient subset",
    }


def criteria(q):
    valid = q["semantic"] and q["valid"] and not q.get("rejected")
    correct = valid and (not q["action"] or q["actual"]["status"] == "known")
    supported = (
        q["proof"] is True
        if q["expected"]["sources"]
        else not q["actual"]["sources"] and not q["actual"]["events"]
    )
    grounded = (
        correct
        and supported
        and not q["proof_error"]
        and not q["ungrounded"]
        and not q["actual"]["detail"]
    )
    return {
        "actions": correct if q["action"] else None,
        "grounded_actions": grounded if q["action"] else None,
        "answers": correct,
        "proved_answers": grounded,
    }


def annotate(group, pairs=()):
    for record in group.values():
        for q in record["questions"]:
            q["criteria"] = criteria(q)
        record["metrics"]["grounded_actions"] = score_axis(record["questions"], "grounded_actions")
    run = judge.aggregate(group, pairs)
    rows = [q for record in group.values() for q in record["questions"]]
    if not pairs:
        run["metrics"]["pairs"] = {**judge.ratio(0, 0), "reason": "unpaired suite"}
    run["criteria"] = {axis: score_axis(rows, axis) for axis in AXES}
    run["sufficient"] = {a: v["rate"] == 1 for a, v in run["criteria"].items()}
    run["unparsed"] = sum(len(g.get("unparsed", {})) for g in group.values())
    run["grants"] = [
        {
            "question": f"{w}/{q['id']}",
            "code": q["actual"]["value"],
            "false": not q["semantic"],
            "ungrounded": q["ungrounded"],
            "reason": q["proof_error"],
        }
        for w, g in group.items()
        for q in g["questions"]
        if q["grant"] and (not q["semantic"] or q["ungrounded"])
    ]
    run["cautious"] = [
        {"question": f"{w}/{q['id']}", "grounded": q["criteria"]["grounded_actions"]}
        for w, g in group.items()
        for q in g["questions"]
        if q["action"] and q["semantic"] and q["actual"]["value"] == "check"
    ]
    return run


def score_axis(rows, axis):
    results = [q["criteria"][axis] for q in rows if q["criteria"][axis] is not None]
    return judge.ratio(sum(results), len(results))


def analyze(suites):
    results = {}
    for axis in AXES:
        passed = []
        for rows in suites.values():
            table = minima(FIELDS, [(r["keep"], r["sufficient"][axis]) for r in rows])
            passed.append(set(map(frozenset, table["sufficient"])))
        common = set.intersection(*passed)
        result = results[axis] = minima(FIELDS, [(k, frozenset(k) in common) for k in powerset()])
        result["witnesses"] = []
        for keep in result["smallest"] or [FIELDS]:
            for removed in keep if result["smallest"] else [None]:
                subset = set(keep) - {removed}
                for name, rows in suites.items():
                    run = next(r for r in rows if set(r["keep"]) == subset)
                    if run["sufficient"][axis]:
                        continue
                    w, q = next(
                        (w, q)
                        for w, g in run["worlds"].items()
                        for q in g["questions"]
                        if q["criteria"][axis] is False
                    )
                    result["witnesses"].append(
                        {
                            "keep": keep,
                            "removed": removed,
                            "suite": name,
                            "question": f"{w}/{q['id']}",
                            "expected": q["expected"],
                            "actual": q["actual"],
                            "reason": q["proof_error"] or q["first_boundary"],
                        }
                    )
                    break
    return results


def historical(row):
    m = row["metrics"]
    return {
        "n": {k: m[k]["n"] for k in ("texts", "links", "semantic", "proof", "actions", "coverage")},
        "unparsed": row["unparsed"],
        "ungrounded": m["ungrounded_grants"],
        "false_close": m["false_close"],
        "false_issue": m["false_issue"],
        "actions": {
            f"{w}/{q['id']}": q["actual"]["value"]
            if q["actual"]["status"] == "known"
            else q["actual"]["status"]
            for w, g in row["worlds"].items()
            for q in g["questions"]
            if q["action"]
        },
        "semantic_losses": row["semantic_losses"],
        "proof_losses": row["proof_losses"],
    }


def history_delta(rows, reference):
    old = {frozenset(r["keep"]): r for r in reference["conditions"]}
    if len(old) != len(powerset()) or len(old) != len(reference["conditions"]):
        raise ValueError("invalid historical matrix")
    diffs = []
    for row in rows:
        prior = old[frozenset(row["keep"])]
        new = historical(row)
        before = {k: prior[k] for k in new}
        if canonical(new) != canonical(before):
            reasons = set()
            for group in row["worlds"].values():
                for q in group["questions"]:
                    if q["actual"]["status"] == "unsupported":
                        reasons.add(q["actual"]["detail"])
                    if q["actual"]["detail"].startswith("uncertain"):
                        reasons.add("incomplete evidence affects applicability")
            if "target" not in row["keep"] and "kind" in row["keep"]:
                reasons.add("checks with no target now classified as incomplete")
            diffs.append(
                {
                    "keep": row["keep"],
                    "changes": list(judge.changes(before, new)),
                    "reasons": sorted(reasons) or ["see individual proof diagnostics"],
                }
            )
    return diffs

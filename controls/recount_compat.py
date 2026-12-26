"""Independent, standard-library recount of a compatibility study after verification.

The full arm supplies the target rows. This checks arithmetic, source bindings
and witnesses. Use the product verifier to check the actual decision semantics.
"""

import json
import sys
from collections import defaultdict
from hashlib import sha256
from itertools import groupby
from pathlib import Path


def check(ok):
    if not ok:
        raise ValueError("inconsistent evidence")


def pack(x):
    return (json.dumps(x, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode()


def rows(file):
    with file.open("rb") as f:
        for raw in f:
            entry = json.loads(raw)
            check(pack(entry) == raw)
            yield entry


def equivalent_classes(points):
    """Sort literal transmissions. Count runs of equal answers inside each class."""
    best = bad = classes = 0
    for _, entries in groupby(sorted(points), key=lambda x: x[0]):
        classes += 1
        counts = [sum(1 for _ in same) for _, same in groupby(entries, key=lambda x: x[1])]
        best += max(counts)
        bad += len(counts) > 1
    return classes, bad, best


def targets(replies):
    return {"exact": replies, "status": [r["status"] for r in replies],
            "support": [[r["evidence"], r["sources"]] for r in replies]}


def inspect(row, case):
    ids = {x["id"]: x["source"] for x in case["history"]["facts"]}
    for family, qs in case["queries"].items():
        for q, reply in zip(qs, row["answers"][family], strict=True):
            check(set(reply) == {"qid", "evidence", "sources", "status"} and reply["qid"] == q["qid"])
            check(reply["status"] in ("allow", "block", "unknown", "conflict", "denied"))
            check(type(q["local"]["reviewed"]) is bool)
            check(reply["evidence"] == sorted(set(reply["evidence"])))
            check(reply["sources"] == sorted(ids[key] for key in reply["evidence"]))
            check(set(reply["sources"]).isdisjoint(q["local"]["hidden"]))
            if reply["status"] == "denied":
                check(not reply["evidence"])
            else:
                check(q["local"]["reviewed"] is True)


def witness(entry, by_case, cases):
    w = entry["witness"]
    if entry["ambiguous"] == 0:
        check(w is None)
        return
    check(type(w) is dict and set(w) == {"cases", "coordinate", "change", "message_sha256"})
    check(type(w["cases"]) is list and len(w["cases"]) == 2)
    i, j = w["cases"]
    check(type(i) is int and type(j) is int and 0 <= i < j < len(cases))
    check(i in by_case and j in by_case and cases[i]["block"] == cases[j]["block"])
    check(pack(cases[i]["queries"]) == pack(cases[j]["queries"]))
    x, y = by_case[i], by_case[j]
    check(x[0] == y[0] and x[1] != y[1])
    check(sha256(x[0]).hexdigest() == w["message_sha256"])
    if entry["target"] != "W":
        q = w["coordinate"]
        left, right = json.loads(x[1]), json.loads(y[1])
        check(type(q) is int and 0 <= q < len(left) == len(right))
        check(pack(left[q]) != pack(right[q]))
    else:
        check(w["coordinate"] is None)
    a, b = [cases[k]["history"]["facts"] for k in (i, j)]
    check(all(r.keys() == s.keys() for r, s in zip(a, b, strict=True)))
    diff = [[n, key, r[key], s[key]] for n, (r, s) in enumerate(zip(a, b, strict=True))
            for key in r if pack(r[key]) != pack(s[key])]
    check(pack(diff) == pack([w["change"]]))


def recount(folder):
    cases = list(rows(folder / "cases.jsonl"))
    measured = rows(folder / "trials.jsonl")
    points = defaultdict(dict)
    counts = defaultdict(lambda: defaultdict(int))
    for i, case in enumerate(cases):
        cohort = case["cohort"]
        for arm in ("full", "no_seen", "no_since", "final"):
            row = next(measured)
            check(row["arm"] == arm and pack(row["index"]) == pack(i))
            inspect(row, case)
            if arm == "full":
                gold = row["answers"]
            first, second, data = [v.encode() for v in row["message"]]
            message = first + second + data
            points[cohort, arm, "none", "W"][i] = message, pack(case["history"]), pack(row["restored"])
            for family, qs in case["queries"].items():
                qbytes = b"".join(map(pack, qs))
                actual = row["answers"][family]
                stats = counts[cohort, arm, family]
                for field, frame in zip(("dictionary", "instruction", "payload", "query", "input", "reply"),
                                        (first, second, data, qbytes, message + qbytes, b"".join(map(pack, actual))),
                                        strict=True):
                    stats[field + "_bytes"] += len(frame)
                stats["questions"] += len(qs)
                stats["histories"] += 1
                for q, a, b in zip(qs, gold[family], actual, strict=True):
                    denied = a["status"] == "denied"
                    check(not denied or pack(a) == pack(b))
                    eligible = {f["id"] for f in case["history"]["facts"]
                                if f["since"] <= q["as_of"] and f["seen"] <= q["known_at"]}
                    premature = not eligible.issuperset(b["evidence"])
                    check(not premature or arm != "full")
                    stats["premature_citations"] += premature
                    stats["required_denials"] += denied
                    stats["extra_denials"] += not denied and b["status"] == "denied"
                for target, expected in targets(gold[family]).items():
                    output = targets(actual)[target]
                    stats[target] += sum(pack(x) == pack(y) for x, y in zip(expected, output, strict=True))
                    points[cohort, arm, family, target][i] = message + qbytes, pack(expected), pack(output)
    end = object()
    check(next(measured, end) is end)
    summary, = rows(folder / "summary.json")
    check(set(summary) == {"format", "matrix", "counts"} and summary["format"] == "compatibility-results/1")
    for entry in summary["matrix"]:
        label = [entry[k] for k in ("cohort", "arm", "family", "target")]
        table = points.pop(tuple(label))
        nclasses, bad, best = equivalent_classes(table.values())
        failures = [i for i, (_, a, b) in table.items() if a != b]
        expected = dict(cohort=label[0], arm=label[1], family=label[2], target=label[3],
                        n=len(table), classes=nclasses, ambiguous=bad, ceiling=best,
                        correct=len(table) - len(failures), blocks=len({cases[i]["block"] for i in table}),
                        blocks_with_error=len({cases[i]["block"] for i in failures}),
                        sufficient=bad == 0, witness=entry["witness"])
        check(pack(entry) == pack(expected) and entry["correct"] <= best)
        if entry["arm"] == "full":
            check(entry["correct"] == best == len(table))
        witness(entry, table, cases)
    for entry in summary["counts"]:
        key = {k: entry[k] for k in ("cohort", "arm", "family")}
        check(pack(entry) == pack(dict(key, **counts.pop(tuple(key.values())))))
    check(not points and not counts and len(summary["matrix"]) == 56 and len(summary["counts"]) == 16)
    print("PASS independent recount", len(cases), "histories, 56 vector cells, 16 cost and query rows")


if __name__ == "__main__":
    try:
        recount(Path(sys.argv[1]))
    except (ValueError, KeyError, TypeError, StopIteration, IndexError, OSError):
        sys.exit("FAIL compatibility recount")

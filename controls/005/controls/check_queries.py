"""Additional public controls. Run from a project root in a pinned SDK environment.

Each pair has one real import, two queries and two different admissible traces.
All labels live on the referee side. This is a local test, without isolation.
"""
from collections import Counter
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
REVIEW = HERE.parent / "KTB_004_review"
sys.path.insert(0, str(REVIEW))
from test_ktb_004_review import receive, evaluate, boundary, receiver, runner
from sparse_reader import predict, project

AXES = ("as_of", "known_at", "subject", "attribute")
READER_PIN = "16cfb00d4426580d1486e50766f663284eff24a4d0ef49516206d8b2c972fa74"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


def lock(cache, key, dispatch):
    if key not in cache:
        cache[key] = None
        cache[key] = dispatch(key)
    require(isinstance(cache[key], bytes), "invalid or repeated failed response")
    return cache[key]


def measure():
    reader_pin = sha((REVIEW / "sparse_reader.py").read_bytes())
    require(reader_pin == READER_PIN, "reader drift")
    raw = (HERE / "queries.json").read_bytes()
    cases = json.loads(raw, object_pairs_hook=boundary.strict)
    require(len(cases) == len({c["id"] for c in cases}) == 16, "case inventory")
    combinations = Counter()
    summary = {k: Counter() for k in ("switch", "stable", "all")}
    results = []
    stock, sparse = {}, {}
    for c in cases:
        tag, axis, group = c["id"], c["axis"], c["group"]
        a, b = c["worlds"]
        queries = [a["query"], b["query"]]
        qa, qb = queries
        require(qa.keys() == qb.keys() and {k for k in qa if qa[k] != qb[k]} == {axis}, tag)
        keys = [x["expected"]["value"] for x in (a, b)]
        require(group == ("switch" if keys[0] != keys[1] else "stable"), tag)
        combinations[(axis, *keys)] += 1
        require(a["events"] != b["events"] and a["expected"]["sources"] != b["expected"]["sources"], tag)
        objects, inverse = receive(c["public"])
        wires = [boundary.frame(objects, q) for q in queries]
        reduced = [project(x) for x in wires]
        deleted = [boundary.frame(objects, {k: v for k, v in q.items() if k != axis}) for q in queries]
        require(wires[0] != wires[1] and reduced[0] == reduced[1] and deleted[0] == deleted[1], tag)
        pair = Counter(pairs=1, questions=2, sparse_collisions=1, single_field_collisions=1)
        answers, references = [], []
        for world, wire, sub in zip((a, b), wires, reduced, strict=True):
            args = c["public"], (wire, inverse), world["query"], world["expected"]
            record = {"frame_sha256": sha(wire)}
            ref = lock(stock, wire, lambda x: receiver.respond("stock", x))
            references.append(json.loads(ref))
            limited = lock(sparse, sub, predict)
            for name, response in (("stock", ref), ("sparse", limited)):
                result = evaluate(*args, response)
                actual = result["actual"]
                exact = result["criteria"]["answers"]
                supported = result["criteria"]["proved_answers"]
                false_grant = actual["value"] == "issue" and not result["semantic"]
                if name == "stock":
                    require(supported and list(actual["events"]) == world["events"]
                            and list(actual["sources"]) == world["expected"]["sources"], (tag, result))
                pair[name + "_exact"] += int(exact)
                pair[name + "_supported"] += int(supported)
                pair[name + "_false_grants"] += int(false_grant)
                pair[name + "_ungrounded_grants"] += int(result["ungrounded"])
                record[name] = result
            answers.append(record)
        require(pair["sparse_supported"] <= 1, tag + " accepted incompatible traces")
        if group == "switch":
            require(pair["sparse_exact"] <= 1, tag + " accepted incompatible decisions")
        # Submit the correct action with the other side's trace to the real judge.
        for i, world in enumerate((a, b)):
            swapped = dict(references[i])
            for field in ("events", "sources"):
                swapped[field] = references[1-i][field]
            result = evaluate(c["public"], (wires[i], inverse), world["query"], world["expected"],
                              json.dumps(swapped).encode())
            require(result["semantic"] and not result["criteria"]["proved_answers"], tag + " proof swap")
            pair["rejected_swapped_traces"] += 1
        for name in ("stock", "sparse"):
            for metric in ("exact", "supported"):
                key = name + "_" + metric
                pair[key + "_both"] += int(pair[key] == 2)
        for k in (group, "all"):
            summary[k].update(pair)
        results.append(dict(id=tag, axis=axis, group=group, counts=pair,
                            sparse_sha256=sha(reduced[0]), one_field_removed_sha256=sha(deleted[0]),
                            answers=answers))
    values = ("issue", "deny")
    require(combinations == Counter((x, a, b) for x in AXES for a in values for b in values),
            "truth table coverage")
    return dict(design="Public calibration on synthetic SDK imports. No private trial.",
                snapshot=runner.snapshot(), sdk=version("portable-memory"),
                queries_sha256=sha(raw), reader_sha256=reader_pin, totals=summary,
                distinct_calls=dict(stock=len(stock), sparse=len(sparse)), observations=results)


if __name__ == "__main__":
    print(json.dumps(measure(), indent=2, sort_keys=True, allow_nan=False))


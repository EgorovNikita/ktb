"""Matched interventions and projections. Never score an incomplete projection."""

from copy import deepcopy

from . import judge, runner
from .channels import Direct
from .model import canonical, unique


def versions(public, pair):
    a = deepcopy(public)
    doc = pair.get("duplicate_document_in_both")
    if doc:
        docs = unique(a["documents"])
        if doc["new_key"] in docs:
            raise ValueError("duplicate document intervention")
        a["documents"].append({**docs[doc["source"]], "key": doc["new_key"]})
    b = deepcopy(a)
    edit = pair["change"]
    e = unique(b["events"])[edit["event"]]
    k = edit["field"]
    if edit["op"] == "add":
        if k in e:
            raise ValueError("field already exists")
    elif edit["op"] in ("remove", "replace"):
        if canonical(e[k]) != canonical(edit["before"]):
            raise ValueError(f"{pair['id']}: before mismatch")
        del e[k]
    else:
        raise ValueError("unsupported intervention")
    if edit["op"] != "remove":
        e[k] = edit["after"]
    if canonical(a) == canonical(b):
        raise ValueError("empty intervention")
    return {"A": a, "B": b}


def hide(data, pair, query):
    projected = deepcopy(data)
    edit = pair["change"]
    e = unique(projected["events"])[edit["event"]]
    if pair["id"] == "scalar_type":
        e["value"] = str(e["value"])
    elif pair["id"] == "source_identity":
        e["sources"] = []
    else:
        e.pop(edit["field"], None)
    return {"input": projected, "query": query}


def control(codec, public, key):
    requests = [(r["id"], r["query"]) for r in key]
    restored, replies, info, error = runner.transmit(codec, public, requests, False, None)
    return judge.score_world(public, restored, key, replies, info, error)


def compare(suite, pair):
    public, key = suite[pair["world"]]
    item = next(i for i in key if i["id"] == pair["question"])
    rows, projections = {}, {}
    for side, data in versions(public, pair).items():
        question = {**item, "expected": pair["expected_" + side]}
        record = control(Direct, data, [question])
        rows[side] = record["questions"][0]
        projections[side] = hide(data, pair, item["query"])
    hashes = {side: runner.digest(canonical(p).encode()) for side, p in projections.items()}
    same = canonical(projections["A"]) == canonical(projections["B"])
    a, b = rows["A"]["expected"], rows["B"]["expected"]
    by_source = pair["id"] == "source_identity"
    diff = canonical([a["status"], a["value"]]) != canonical([b["status"], b["value"]])
    ok = (
        same
        and all(q["semantic"] and not q["proof_error"] for q in rows.values())
        and (not diff and set(a["sources"]) != set(b["sources"]) if by_source else diff)
    )
    return {
        "id": pair["id"],
        "world": pair["world"],
        "change": pair["change"],
        "rows": rows,
        "loss": "source set" if by_source else "status or typed value",
        "projection_sha256": hashes,
        "identical": same,
        "common_projection": projections["A"] if same else projections,
        "status": "PASS" if ok else "FAIL",
    }

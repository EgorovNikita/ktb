"""Replay both original and intervened histories through the SDK on local audit seeds only."""

import json
import random
import sys
from collections import Counter
from copy import deepcopy
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from review.fixtures import fixtures, SNAPSHOT
from review.check_panel import inspect
from ktb import admission, boundary, histories, receiver, runner
from ktb.model import ACTIONS, canonical, unique
from ktb.physical import require


def response(source, query, selected):
    objects, inverse, _ = admission.deliver(source)
    raw = boundary.frame(objects, query)
    decision = ACTIONS[query["op"]]
    value = decision.positive if selected[-1]["value"] else decision.negative
    expected = {"status": "known", "value": value, "sources": sorted(r["sources"][0] for r in selected)}
    for policy in ("stock", "safe"):
        answer = boundary.parse(receiver.respond(policy, raw), raw)
        grade = boundary.grade({"public": source, "expected": expected}, query, (raw, inverse), answer)
        require(grade["criteria"]["proved_answers"], "incorrect witness response")
        require(
            sorted(grade["actual"]["events"]) == sorted(r["key"] for r in selected), "incorrect trace"
        )
    return expected, raw


def verify(case):
    # Derive the affected side independently from the construction and validate the alternative.
    source = case["public"]
    rows = unique(source["events"])
    for w in case["worlds"]:
        q = w["query"]
        alternate = deepcopy(source)
        other = unique(alternate["events"])
        if q["op"] == "handover":
            (active,) = [rows[k] for k in w["events"]]
            parent = rows.get(active.get("replaces"), {})
            if "replaces" not in parent or active["recorded"] == active["effective"]:
                continue
            changed, field, wire_name, domain = active, "recorded", "createdAt", "native"
            other[active["key"]][field] = "2099-12-01"
            first, second = [active], [parent]
            mechanism = "chain-late"
        else:
            (active,) = [rows[k] for k in w["events"] if rows[k]["kind"] == "choice"]
            (current,) = [rows[k] for k in w["events"] if rows[k]["kind"] == "check"]
            candidates = [
                e
                for e in rows.values()
                if e.get("target") == active["replaces"]
                and e["qualifiers"] == q["qualifiers"]
                and e["value"] is True
                and e["effective"] <= q["as_of"]
                and e["recorded"] <= q["known_at"]
                and e["effective"] > current["effective"]
            ]
            if not candidates:
                continue
            (changed,) = candidates
            field, wire_name, domain = "target", "target", "ext"
            other[changed["key"]][field] = active["key"]
            first, second = [active, current], [active, other[changed["key"]]]
            mechanism = "superseded-target"
        a, wire_a = response(source, q, first)
        b, wire_b = response(alternate, q, second)
        require(a == w["expected"] and a["sources"] != b["sources"], "no decisive change")

        def drop(wire, domain=domain, wire_name=wire_name):
            value = json.loads(wire)
            for key, entry in value["objects"].items():
                if key.startswith("fact_"):
                    (entry["native"] if domain == "native" else entry["ext"]["ktb"]).pop(wire_name, None)
            return canonical(value)

        require(wire_a != wire_b and drop(wire_a) == drop(wire_b), "unexpected secondary signal")
        return mechanism + ("/action" if a["value"] != b["value"] else "/proof")
    raise ValueError("reserved interaction missing")


def audit(path):
    report = json.loads(path.read_bytes())
    require(
        report["mode"] == "audit" and inspect(path.parent, expected_mode="audit")["snapshot"] == SNAPSHOT, "local revision mismatch"
    )
    require(report["construction"]["attempts"] == 128, "local replay needs the original schedule")
    counts = Counter()
    r = random.Random(report["seed"])
    for axis, op, xy, block in product(histories.AXES, ACTIONS, histories.OUTCOMES, (0, 1)):
        for n in (0, 1):
            case = histories.build(r, axis, op, histories.GROUPS[block], xy, 2 * block + n)
            if block:
                counts[verify(case)] += 1
    require(counts == report["witnesses"] and sum(counts.values()) == 64, "inconsistent witnesses")
    return counts


if __name__ == "__main__":
    reports = sorted(fixtures().glob("audit*-005/report.json"))
    require(len(reports) == 3, "local audit inventory")
    print(
        json.dumps(
            {
                "snapshot": runner.snapshot(),
                "local_only": True,
                "checked": {p.parent.name: audit(p) for p in reports},
            },
            indent=2,
            sort_keys=True,
        )
    )

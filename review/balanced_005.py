"""Equal coverage of five operations in an auxiliary public panel.

Expected states and proof sets are assigned by construction before delivery.
The generator, panel and output are separate from the KTB-005/2 private plan.
"""

import argparse
import json
import random
import sys
from collections import Counter
from datetime import date, timedelta
from itertools import product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ktb import admission, boundary, comparison, receiver, runner
from ktb.model import canonical
from ktb.physical import require

OPS = ("current", "reason", "verified", "handover", "release")
AXES = ("subject", "attribute", "as_of", "known_at")
# Two exposures on each side per state in every axis and operation.
FIRST = ("AA", "BB", "AC", "CB", "BD", "DA", "CD", "DC")
SECOND = ("AB", "AD", "BA", "BD", "CA", "CC", "DB", "DC")
BLOCKS = (FIRST, SECOND, tuple(p[::-1] for p in FIRST), tuple(p[::-1] for p in SECOND))
DECISIONS = {
    "handover": ("issue", "deny", "check", "check"),
    "release": ("close", "check", "check", "check"),
}
CLOCK = {"as_of", "known_at"}


def generate(rng, op, axis, pair):
    def tag():
        return "%024x" % rng.getrandbits(96)

    start = date(2020, 1, 1) + timedelta(days=rng.randrange(1500))

    def day(i):
        return (start + timedelta(days=i)).isoformat()

    scope = {"environment" if op in ("verified", "release") else "recipient": tag()[:8]}
    left = {
        "op": op,
        "subject": "Station " + tag()[:8],
        "attribute": "Slot " + tag()[:8],
        "qualifiers": scope,
        "as_of": day(20),
        "known_at": day(26),
    }
    right = left.copy()
    if axis in CLOCK:
        left[axis] = day(10) if axis == "as_of" else day(21)
    else:
        right[axis] = ("Station " if axis == "subject" else "Slot ") + tag()[:8]
    source = {"events": [], "documents": []}
    events = source["events"]
    alternatives = []
    # The current values are deliberately indistinguishable as untyped strings.
    labels = {
        "current": (True, "true"),
        "reason": ("Spare capacity " + tag()[:8], "Local supply " + tag()[:8]),
    }
    values = labels.get(op, (True, False))
    for side, (state, query) in enumerate(zip(pair, (left, right), strict=True)):
        late = side == 1 and axis == "known_at"
        window = axis == "as_of"
        active = day(12) if window and side == 1 else day(2)
        logged = day(23) if late else active
        expires = day(12) if window and side == 0 else day(33)

        def add(
            kind,
            value,
            qualifiers=scope,
            *,
            query=query,
            active=active,
            logged=logged,
            expires=expires,
            **fields,
        ):
            doc = tag()
            source["documents"].append({"key": doc, "text": "Decision log " + tag() + "."})
            row = {
                "key": tag(),
                "actor": "probe" if kind == "check" else "owner",
                "kind": kind,
                "sources": [doc],
                "qualifiers": qualifiers,
                "value": value,
                "subject": query["subject"],
                "attribute": query["attribute"],
                "effective": active,
                "recorded": logged,
                "until": expires,
            }
            row.update(fields)
            events.append(row)
            return row

        if late:
            for prev in list(events):
                if prev["kind"] == "option":
                    continue
                # A late notice retires a prior assertion even after its own expiry.
                add(
                    prev["kind"],
                    prev["value"],
                    prev["qualifiers"],
                    effective=day(5),
                    until=day(9),
                    replaces=prev["key"],
                    **({"target": prev["target"]} if "target" in prev else {}),
                )
        evidence = []
        indexes = {"A": (0,), "B": (1,), "C": (0, 1), "D": ()}[state]
        if op in ("release", "verified"):
            selected = add("choice", tag(), {})
            if indexes or op == "release":
                evidence.append(selected)
            for i in indexes:
                evidence.append(add("check", values[i], target=selected["key"]))
        elif op == "reason":
            selected = tag()
            for i in indexes:
                evidence.append(add("choice", selected, reason=values[i]))
            if not indexes:
                add("choice", selected)
        else:
            for i in indexes:
                evidence.append(add("fact" if op == "current" else "rule", values[i]))
        add("option", tag())
        if op in DECISIONS:
            status, value = "known", DECISIONS[op]["ABCD".index(state)]
        else:
            status = {"C": "conflict", "D": "unknown"}.get(state, "known")
            value = values[indexes[0]] if status == "known" else None
        expected = {
            "status": status,
            "value": value,
            "sources": sorted(e["sources"][0] for e in evidence),
        }
        alternatives.append((query, expected, sorted(e["key"] for e in evidence)))
    for rows in source.values():
        rng.shuffle(rows)
    require({k for k in left if left[k] != right[k]} == {axis}, "second query coordinate")
    return source, alternatives


def inspect_pair(ledger, rng, op, axis, pair):
    source, alternatives = generate(rng, op, axis, pair)
    objects, inv, packet = admission.deliver(source)
    hidden = []
    sides = []
    for query, expected, ids in alternatives:
        wire = boundary.frame(objects, query)
        blind = json.loads(wire)
        del blind["query"][axis]
        hidden.append(admission.encode(blind))
        answers = {}
        for policy in ("stock", "safe"):
            reply = ledger.ask(policy, wire)
            grade = boundary.grade({"public": source, "expected": expected}, query, (wire, inv), reply)
            require(
                grade["criteria"]["proved_answers"] and not grade["ungrounded"], "wrong answer or proof"
            )
            require(sorted(grade["actual"]["events"]) == ids, "wrong cited events")
            answers[policy] = reply
        sides.append(
            {
                "wire_sha256": runner.digest(wire),
                "query": query,
                "expected": expected,
                "events": ids,
                "answers": answers,
            }
        )
    boundary.collision(*hidden)
    a, b = sides
    require(a["wire_sha256"] != b["wire_sha256"], "identical full observations")
    require(a["expected"]["sources"] != b["expected"]["sources"], "no change in required evidence")
    change = (
        "proof_only"
        if canonical(boundary.normalized(a["expected"])) == canonical(boundary.normalized(b["expected"]))
        else "answer"
    )
    return {
        "operation": op,
        "axis": axis,
        "states": pair,
        "change": change,
        "sides": sides,
        "packet_sha256": packet,
        "hidden_sha256": runner.digest(hidden[0]),
        "source": source,
    }


def measure(seed):
    report = comparison.metadata(seed, {})
    require(report["sdk"] == "0.5.0", "portable-memory 0.5.0 required")
    report.update(
        protocol="KTB-005/balanced",
        mode="public",
        script_sha256=runner.digest(Path(__file__).read_bytes()),
    )
    rng = random.Random(seed)
    ledger = boundary.Ledger(receiver.respond)
    observations = []
    stats = {op: Counter() for op in OPS}
    for op, i, j in product(OPS, range(4), range(8)):
        axis, pair = AXES[i], BLOCKS[i][j]
        item = inspect_pair(ledger, rng, op, axis, pair)
        observations.append(item)
        stats[op].update(pair)
        stats[op].update([item["change"]])
        stats[op].update(queries=2, pairs=1, stock_supported=2, safe_supported=2)
    require(
        ledger.calls == {"stock": 320, "safe": 320}
        and all(c[k] == 16 for c in stats.values() for k in "ABCD"),
        "unbalanced coverage",
    )
    report.update(
        status="PASS",
        states={
            "A": "first supported value",
            "B": "second supported value",
            "C": "conflicting evidence",
            "D": "missing evidence",
        },
        totals=stats,
        observations=observations,
        calls=ledger.calls,
    )
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=False, parents=True)
    result = measure(args.seed)
    (args.out / "report.json").write_bytes(admission.encode(result))
    print(result["status"], json.dumps(result["totals"], indent=2))

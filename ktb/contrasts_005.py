"""Matched single-field interventions. The hidden projection is checked after SDK import."""

import json
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, timedelta

from . import admission, boundary, histories, judge, runner
from .model import ACTIONS, canonical, unique
from .physical import require

# (operation, source coordinate, accepted object section, actual hidden field)
FIELDS = {
    "target": ("release", "target", "ext", "target"),
    "expiry": ("release", "until", "native", "tValidTo"),
    "priority": ("release", "effective", "native", "tValidFrom"),
    "registration": ("release", "recorded", "native", "createdAt"),
    "scope": ("handover", "qualifiers", "query", "qualifiers"),
    "predecessor": ("handover", "replaces", "native", "supersededBy"),
    "role": ("handover", "kind", "ext", "kind"),
    "absence": ("handover", "qualifiers", "ext", "qualifiers"),
}


def build(rng, axis, index):
    op, field, section, _ = FIELDS[axis]
    anchor = date(2022, 1, 1) + timedelta(days=rng.randrange(1400))

    def day(n):
        return (anchor + timedelta(days=n)).isoformat()

    def token():
        return "%024x" % rng.getrandbits(96)

    key = "recipient" if op == "handover" else "environment"
    scope, other = {key: token()[:8]}, {key: token()[:8]}
    q = {
        "op": op,
        "subject": "Depot " + token()[:8],
        "attribute": "Gate " + token()[:8],
        "qualifiers": scope,
        "as_of": day(20),
        "known_at": day(22),
    }
    events, docs = [], []

    def add(kind, value, start, registered, qualifiers=None, **kw):
        doc = token()
        docs.append({"key": doc, "text": "Register entry " + token()[: rng.randrange(8, 22)] + "."})
        row = {
            "key": token(),
            "sources": [doc],
            "subject": q["subject"],
            "attribute": q["attribute"],
            "actor": {"check": "probe", "choice": "owner", "rule": "manager"}[kind],
            "kind": kind,
            "value": value,
            "effective": day(start),
            "recorded": day(registered),
            "qualifiers": scope if qualifiers is None else qualifiers,
        }
        row.update(kw)
        events.append(row)
        return row

    x, y = histories.OUTCOMES[index % 4]
    action = ACTIONS[op]

    def outcome(bit):
        return action.positive if bit else action.negative

    alt_query = deepcopy(q)
    if op == "release":
        chosen = add("choice", token(), 3, 3, {})
        link = chosen["key"]
        first = add("check", x, 10, 12, target=link)
        edit = add("check", y, 14, 16, target=link)
        if axis == "target":
            # Expiry instead of replacement keeps the reserved query interaction out of calibration.
            past = add("choice", token(), 1, 1, {}, until=day(3))
            edit[field], replacement = past["key"], link
        elif axis == "expiry":
            edit[field], replacement = day(20), day(21)
        elif axis == "priority":
            edit[field], replacement = day(9), day(11)
        else:
            edit["effective"] = first["effective"]
            edit[field], replacement = day(11), day(13)
        left = histories.world(q, outcome(x), chosen, first)
        right = histories.world(alt_query, outcome(y), chosen, edit)
    elif axis == "predecessor":
        # Explicit end dates prevent a leak through derived native expiry fields.
        first = add("rule", x, 4, 5, until=day(26))
        second = add("rule", y, 5, 6, until=day(26))
        edit = add("rule", bool(rng.getrandbits(1)), 12, 12, until=day(18), replaces=second["key"])
        replacement = first["key"]
        left = histories.world(q, outcome(x), first)
        right = histories.world(alt_query, outcome(y), second)
    elif axis == "scope":
        first = add("rule", x, 5, 6)
        second = add("rule", y, 5, 6, other)
        alt_query[field] = other
        left = histories.world(q, outcome(x), first)
        right = histories.world(alt_query, outcome(y), second)
    elif axis == "role":
        first = add("rule", x, 8, 8)
        edit = add("rule", not x, 8, 8)
        replacement = "fact"
        left = histories.world(q, "check", first, edit)
        right = histories.world(alt_query, outcome(x), first)
    else:
        edit = add("rule", x, 7, 9)
        replacement = other
        left = histories.world(q, outcome(x), edit)
        right = histories.world(alt_query, "check")

    for _ in range(rng.randrange(0, 7)):
        add(
            "rule",
            bool(rng.getrandbits(1)),
            rng.randrange(1, 22),
            rng.randrange(1, 24),
            {key: token()[:8]},
        )
    rng.shuffle(events)
    rng.shuffle(docs)
    original = {"events": events, "documents": docs}
    alternative = deepcopy(original)
    if section != "query":
        unique(alternative["events"])[edit["key"]][field] = replacement
    sides = [(original, left), (alternative, right)]
    if index >= 4:
        sides.reverse()
    return {
        "axis": axis,
        "alternatives": [p for p, _ in sides],
        "worlds": [w for _, w in sides],
        "group": "switch" if left["expected"]["value"] != right["expected"]["value"] else "stable",
    }


def validate_change(case):
    a, b = deepcopy(case["alternatives"])
    q, t = [deepcopy(w["query"]) for w in case["worlds"]]
    op, field, section, _ = FIELDS[case["axis"]]
    require(q["op"] == t["op"] == op, "operation drift")
    if section == "query":
        require(q.pop(field) != t.pop(field), "unchanged query")
    else:
        unequal = [
            (x, y) for x, y in zip(a["events"], b["events"], strict=True) if canonical(x) != canonical(y)
        ]
        require(len(unequal) == 1, "expected one changed assertion")
        x, y = unequal[0]
        require(canonical(x.pop(field)) != canonical(y.pop(field)), "missing intervention")
    require(canonical([a, q]) == canonical([b, t]), "a second coordinate changed")


def project(wire, axis):
    data = json.loads(wire, object_pairs_hook=boundary.strict)
    _, _, section, field = FIELDS[axis]
    if section == "query":
        del data["query"][field]
    else:
        for key, entry in data["objects"].items():
            if key.startswith("fact_"):
                part = entry["native"] if section == "native" else entry["ext"]["ktb"]
                part.pop(field, None)
    return admission.expand(wire, admission.encode(data))


@dataclass(frozen=True)
class FieldPair(admission.Pair):
    def check(self):
        validate_change(self.case)
        for i, lane in enumerate(self.inputs):
            require(lane == project(lane["stock"], self.case["axis"]), "field projection drift")
            require(
                {p: runner.digest(w) for p, w in lane.items()} == self.digests[i], "field digest drift"
            )
        boundary.collision(*(lane["constant"] for lane in self.inputs))
        require(self.inputs[0]["stock"] != self.inputs[1]["stock"], "identical full observations")


def admit(case):
    validate_change(case)
    axis = case["axis"]
    inputs, proofs, packet = [], [], []
    op = FIELDS[axis][0]
    for i, (public, w) in enumerate(zip(case["alternatives"], case["worlds"], strict=True)):
        require(histories.signature(public, op)[1] == "familiar", "reserved field control")
        objects, inverse, digest = admission.deliver(public)
        if i == 0:
            inv = inverse
        require(inverse == inv, "identifier drift")
        wire = boundary.frame(objects, w["query"])
        inputs.append(project(wire, axis))
        packet.append(digest)
        peers, checks = judge.decisive(w["query"], unique(public["events"]))
        require(sorted(r["key"] for r in peers + checks) == w["events"], "wrong field evidence")
        answer = {
            "status": "known",
            "value": w["expected"]["value"],
            "detail": "",
            "events": sorted(inv.inverse().events[k] for k in w["events"]),
            "sources": sorted(inv.inverse().docs[k] for k in w["expected"]["sources"]),
        }
        proof = boundary.parse(admission.encode(answer), wire)
        correct = admission.grade(case, i, wire, inv, proof)
        require(
            correct["criteria"]["proved_answers"] and not correct["proof_error"], "invalid field key"
        )
        proofs.append(proof)
    require(proofs[0]["sources"] != proofs[1]["sources"], "shared field proof")
    require((proofs[0]["value"] == proofs[1]["value"]) == (case["group"] == "stable"), "field group")
    for i in range(2):
        other = proofs[1 - i]
        wire = inputs[i]["stock"]
        swapped = dict(proofs[i], events=other["events"], sources=other["sources"])
        g = admission.grade(case, i, wire, inv, boundary.parse(admission.encode(swapped), wire))
        require(g["semantic"] and not g["criteria"]["proved_answers"], "wrong field proof accepted")
    pins = tuple({p: runner.digest(w) for p, w in lane.items()} for lane in inputs)
    pair = FieldPair(case, "contrast", [axis], inv, tuple(inputs), pins, proofs, packet)
    pair.check()
    return pair


def series(rng):
    cases = [admit(build(rng, axis, i)) for axis in FIELDS for i in range(8)]
    rng.shuffle(cases)
    return cases

"""Validate construction, actual delivery and evidence before admitting any prediction."""

import json
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from . import (
    boundary,
    criteria,
    histories,
    judge,
    physical,
    rank_reader,
    relevance,
    runner,
    sparse_reader,
)
from .model import Answer, canonical, unique
from .physical import require

POLICIES = ("stock", "sparse", "constant")
PANEL = (*POLICIES, "latest_scoped", "native_rank", "safe")


def encode(value):
    return canonical(value).encode()


def project(wire, axis):
    data = json.loads(wire, object_pairs_hook=boundary.strict)
    require(set(data) == {"query", "objects"} and encode(data) == wire, "invalid full frame")
    query = data["query"]
    require(
        set(query) == {*histories.AXES, "op", "qualifiers"} and axis in histories.AXES, "query schema"
    )
    del query[axis]
    return expand(wire, encode(data))


def expand(wire, masked):
    return {
        "stock": wire,
        "sparse": sparse_reader.project(wire),
        "constant": masked,
        "latest_scoped": rank_reader.project(wire, True),
        "native_rank": rank_reader.project(wire, False),
        "safe": wire,
    }


def checked_inputs(wires, axis):
    a, b = [project(w, axis) for w in wires]
    require(a["stock"] != b["stock"], "no contrast")
    for policy in ("sparse", "constant"):
        boundary.collision(a[policy], b[policy])
    return a, b


def deliver(public):
    for row in public["events"]:
        require(isinstance(row.get("qualifiers"), dict), "v2 requires explicit scope")
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        source = physical.source(root, "neutral", public)
        decoded, inv, packet = physical.restrict(source, root / "trial.mem", criteria.FIELDS)
    restored = inv.apply(decoded["views"]["agreed"])
    for k in ("events", "documents"):
        require(encode(unique(restored[k])) == encode(unique(public[k])), "delivery drift")
    return decoded["objects"], inv, packet["accepted_sha256"]


def grade(case, i, wire, inverse, answer):
    w = case["worlds"][i]
    return boundary.grade(
        {
            "public": case["alternatives"][i] if "alternatives" in case else case["public"],
            "expected": w["expected"],
        },
        w["query"],
        (wire, inverse),
        answer,
    )


@dataclass(frozen=True)
class Pair:
    case: dict
    split: str
    features: list
    inverse: object
    inputs: tuple
    digests: tuple
    proofs: list
    packet: str
    witness: dict | None = None

    def check(self):
        for lane, pins in zip(self.inputs, self.digests, strict=True):
            require({p: runner.digest(w) for p, w in lane.items()} == pins, "input digest changed")
        require(
            checked_inputs([x["stock"] for x in self.inputs], self.case["axis"]) == self.inputs,
            "projection changed",
        )


def admit(case, split):
    left, right = case["worlds"]
    axis = case["axis"]
    a, b = left["query"], right["query"]
    require(
        a.keys() == b.keys() and {k for k in a if encode(a[k]) != encode(b[k])} == {axis},
        "expected one changed coordinate",
    )
    op = a["op"]
    features, candidate = histories.signature(case["public"], op)
    witness = relevance.witness(case) if candidate == "held_out" else None
    observed = "held_out" if witness else "familiar"
    require(split == observed, "reserved structure lacks a query-specific witness or split drift")
    unchanged = case["group"] == "unchanged"
    stable = left["expected"]["value"] == right["expected"]["value"]
    require(
        (unchanged and stable) or case["group"] == ("stable" if stable else "switch"), "wrong stratum"
    )
    objects, inv, packet = deliver(case["public"])
    wires = [boundary.frame(objects, q) for q in (a, b)]
    inputs = checked_inputs(wires, axis)
    pins = tuple({p: runner.digest(w) for p, w in d.items()} for d in inputs)
    proofs = []
    history = unique(case["public"]["events"])
    for i, world in enumerate((left, right)):
        # No reader prediction. Establish a unique decisive rule or targeted check.
        peers, checks = judge.decisive(world["query"], history)
        decisive = peers + checks
        if decisive:
            require(len(peers) == 1 and len(checks) == int(op == "release"), "nonunique decisive set")
            require(type(decisive[-1]["value"]) is bool, "real Boolean evidence required")
        else:
            require(unchanged, "missing proof")
        require(sorted(r["key"] for r in decisive) == sorted(world["events"]), "wrong evidence")
        answer = Answer(**world["expected"], events=world["events"])
        submitted = asdict(inv.inverse().translate(answer))
        proof = boundary.parse(encode(submitted), wires[i])
        result = grade(case, i, wires[i], inv, proof)
        require(result["criteria"]["proved_answers"], "construction rejected by judge")
        proofs.append(proof)
    # The judge requires exactly the expected source set. Distinct required sets
    # exclude every common complete trace, including a union of the two proofs.
    require((proofs[0]["sources"] == proofs[1]["sources"]) == unchanged, "trace intersection")
    for i in range(2):
        other = proofs[1 - i]
        swap = dict(proofs[i], events=other["events"], sources=other["sources"])
        test = grade(case, i, wires[i], inv, boundary.parse(encode(swap), wires[i]))
        require(
            test["semantic"] and test["criteria"]["proved_answers"] == unchanged, "proof substitution"
        )
    return Pair(case, split, features, inv, inputs, pins, proofs, packet, witness)


class Replies:
    """One response per policy and actual input, including a permanent failed slot."""

    def __init__(self, dispatch, policies=POLICIES):
        self.policies = policies
        self.dispatch = dispatch
        self.locked = {}

    def invoke(self, policy, wire, full):
        key = policy, wire
        require(policy in self.policies and key not in self.locked, "second invocation")
        self.locked[key] = None
        raw = self.dispatch(policy, wire)
        require(type(raw) is bytes, "non-byte response")
        answer = boundary.parse(raw, full)
        require(answer["status"] != "known" or type(answer["value"]) is str, "invalid action type")
        require(encode(answer) == raw, "noncanonical reply")
        self.locked[key] = raw

    def lock(self, series):
        pairs = [pair for batch in series.values() for pair in batch]
        for pair in pairs:
            pair.check()
        for policy in sorted(self.policies, key=lambda p: p in ("stock", "safe")):
            for pair in pairs:
                for lane in pair.inputs:
                    key = (policy, lane[policy])
                    if key not in self.locked:
                        self.invoke(*key, lane["stock"])
                    require(self.locked[key] is not None, "prediction failed")
                    boundary.parse(self.locked[key], lane["stock"])

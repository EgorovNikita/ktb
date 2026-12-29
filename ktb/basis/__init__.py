"""Recheck one task at a trusted cut. These functions never authorize writes."""

import re
from hashlib import sha256

from ktb.compat.schema import line, loads
from ktb.continuation import Session, _name
from ktb.cut_reader import select
from ktb.resume import engine

PROFILE = "task.basis/1.0.0"
KINDS = ("test", "review")


def _check(ok):
    if not ok:
        raise ValueError("invalid task basis")


def _shape(obj, fields):
    _check(type(obj) is dict and obj.keys() == set(fields.split()))


def _hex(value, size=40):
    _check(type(value) is str and len(value) == size and re.fullmatch("[a-f0-9]+", value)
           and value != "0" * size)


def _scope(scope):
    _shape(scope, "space project task")
    for value in scope.values():
        _name(value)


def _cards(rows):
    _check(type(rows) is list and len(rows) <= 4096)
    engine._index(rows)  # Check conflicts even outside the cut.
    for card in rows:
        _check(card["rev"] > 0)
        for key in ("goal", "source", "owner"):
            if card[key] is not None:
                _name(card[key])


def identity(history):
    _shape(history, "profile scope records")
    _check(history["profile"] == "taskstate/1.1.0")
    _scope(history["scope"])
    _cards(history["records"])
    return sha256(line(history)[:-1]).hexdigest()


def encode(record):
    """Canonical detached assertion. Transport its trusted pin separately."""
    _shape(record, "profile history scope card head tree kind issuer passed at until")
    _check(record["profile"] == PROFILE and record["kind"] in KINDS)
    _hex(record["history"], 64)
    _scope(record["scope"])
    _cards([record["card"]])
    for key in ("head", "tree"):
        _hex(record[key])
    _name(record["issuer"])
    _check(type(record["passed"]) is bool)
    _check(engine._number(record["at"]) and engine._number(record["until"]))
    return line(record)


def _collect(evidence, pin, scope, card):
    _check(type(evidence) is list and len(evidence) <= 2)
    found = {}
    for pair in evidence:
        _check(type(pair) is tuple and len(pair) == 2)
        raw, seal = pair
        _hex(seal, 64)
        _check(type(raw) is bytes and len(raw) <= 4096 and sha256(raw).hexdigest() == seal)
        item = loads(raw)
        _check(encode(item) == raw)
        _check(item["history"] == pin and item["scope"] == scope and item["card"] == card)
        _check(item["kind"] not in found)
        found[item["kind"]] = item
    return found


def _facts(history, pin, scope, cut):
    _scope(scope)
    _hex(pin, 64)
    _check(identity(history) == pin and type(cut) is dict and engine._number(cut.get("now")))
    prefix = [r for r in history["records"] if r["seen"] <= cut["now"]]
    rows = select(prefix, cut, "target")
    if rows is None or history["scope"] != scope:
        return engine._blank("denied", "stop"), None
    answer = Session(budget=None).read(rows, cut)["answer"]
    _check(answer is not None)
    return answer, rows[0] if rows else None


def _reason(answer, cut):
    if answer["rev"] is None:
        return answer["stage"]
    receipt = cut["journal"].get(answer["goal"])
    if receipt:
        return receipt
    if answer["stage"] != "approved":
        return answer["stage"]
    if answer["owner"] != cut["actor"]:
        return "reassigned"
    return "expired" if cut["now"] >= cut["until"] else "revoked"


def assess(history, pin, scope, cut, state, trust, evidence):
    """Holder-only API. Use current independent state, policy, trust and pins."""
    answer, card = _facts(history, pin, scope, cut)

    def result(step, reason):
        return dict(answer=answer, step=step, reason=reason)

    if answer["next"] != "prepare":
        return result(answer["next"], _reason(answer, cut))
    _shape(state, "project head tree clean")
    _check(state["project"] == scope["project"] and type(state["clean"]) is bool)
    _hex(state["head"])
    _hex(state["tree"])
    _shape(trust, "test review")
    for issuer in trust.values():
        _name(issuer)
    _check(trust["test"] != trust["review"])
    if not state["clean"]:
        return result("stop", "dirty")
    proofs = _collect(evidence, pin, scope, card)
    for kind in KINDS:
        item = proofs.get(kind)
        if not item or item["issuer"] in cut["hidden"]:
            return result(kind, "unavailable")
        if item["issuer"] != trust[kind] or (kind == "review" and item["issuer"] == card["owner"]):
            return result(kind, "untrusted")
        if not item["passed"]:
            return result(kind, "failed")
        if not item["at"] <= cut["now"] < item["until"]:
            return result(kind, "outside-window")
        if any(state[k] != item[k] for k in ("head", "tree")):
            return result(kind, "version-changed")
    return result("stage", "matched")


def calibrate(case):
    """Trusted teaching snapshots only. Equality here assumes synthetic success."""
    _shape(case, "id history cut git")
    _name(case["id"])
    h, git = case["history"], case["git"]
    _shape(git, "head checked reviewed")
    _hex(git["head"])
    for key in ("checked", "reviewed"):
        if git[key] is not None:
            _hex(git[key])
    answer, _ = _facts(h, identity(h), h["scope"], case["cut"])
    step = answer["next"]
    if step == "prepare":
        step = "stage"
        for key, kind in zip(("checked", "reviewed"), KINDS):
            if git[key] != git["head"]:
                step = kind
                break
    return dict(id=case["id"], answer=answer, step=step)

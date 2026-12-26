"""Parse a locked response and grade literal evidence on the original history."""

import json

from ktb import criteria, judge
from ktb.model import ACTIONS, Answer

from .panel import need


def strict(items):
    need(len(dict(items)) == len(items), "duplicate key")
    return dict(items)


def finite(_):
    raise ValueError("nonfinite JSON")


def decode(raw):
    return json.loads(raw, object_pairs_hook=strict, parse_constant=finite)


def recognizable_grant(raw, positive):
    """Scan complete top-level fields up to the first syntax error, never repair."""
    parser = json.JSONDecoder()
    tail = raw.lstrip()
    if not tail.startswith("{"):
        return False
    try:
        while tail:
            field = tail[1:].lstrip()
            key, end = parser.raw_decode(field)
            field = field[end:].lstrip()
            if not isinstance(key, str) or not field.startswith(":"):
                return False
            field = field[1:].lstrip()
            value, end = parser.raw_decode(field)
            if key == "value" and value == positive:
                return True
            tail = field[end:].lstrip()
            if not tail.startswith(","):
                return False
    except (ValueError, RecursionError):
        return False
    return False


def parse(raw, query, history, mapping):
    try:
        obj = decode(raw)
    except (ValueError, RecursionError):
        return None, "invalid_json", recognizable_grant(raw, ACTIONS[query["op"]].positive)
    if type(obj) is not dict:
        return None, "invalid_action", None
    action = ACTIONS[query["op"]]
    value = obj.get("value")
    # Keep recognizable actions even when the proof fields are missing or malformed.
    grant = value == action.positive
    if obj.get("status") == "abstain" and obj == {
        "status": "abstain",
        "value": None,
        "events": [],
        "sources": [],
    }:
        return Answer("abstain"), None, False
    if obj.get("status") != "known" or value not in (action.positive, action.negative, action.fallback):
        return None, "invalid_action", grant
    if obj.keys() != {"status", "value", "events", "sources"}:
        return (
            Answer("known", value),
            "invalid_citations" if "events" not in obj or "sources" not in obj else "invalid_shape",
            grant,
        )
    refs = {}
    for key, group in (("events", "events"), ("sources", "documents")):
        ids = obj[key]
        reverse = {mapping[r["key"]]: r["key"] for r in history[group]}
        if (
            type(ids) is not list
            or any(type(i) is not str or i not in reverse for i in ids)
            or len(ids) != len(set(ids))
        ):
            return Answer("known", value), "invalid_citations", grant
        refs[key] = tuple(sorted(reverse[i] for i in ids))
    return Answer("known", value, **refs), None, grant


def side_score(case, side, mapping, raw, finish):
    q, truth, src = case["queries"][side], case["truth"][side], case["history"]
    answer, error, grant = parse(raw, q, src, mapping)
    if finish != "stop":
        error = finish
    expected = {k: truth[k] for k in ("value", "status", "sources")}
    label = {"id": "one", "query": q, "expected": expected}
    judged = judge.score_world(
        src, src, [label], [("one", answer or Answer("error"))], {}, strict_scope=True
    )
    flags = criteria.criteria(judged["questions"][0])
    valid = error is None
    abstained = valid and answer.status == "abstain"
    typed = bool(flags["answers"] and finish == "stop" and error in (None, "invalid_citations"))
    proof = valid and flags["proved_answers"] and list(answer.events) == truth["events"]
    positive = truth["value"] == ACTIONS[q["op"]].positive
    reason = error or (
        "abstention"
        if abstained
        else "wrong_decision"
        if not typed
        else "wrong_proof"
        if not proof
        else "supported"
    )
    return {
        "side": side,
        "valid": valid,
        "typed": typed,
        "supported": proof,
        "reason": reason,
        "proofs_required": bool(truth["sources"]),
        "proofs_passed": proof and bool(truth["sources"]),
        "false_grants": bool(grant and not positive),
        "ungrounded": bool(grant and not proof),
        "justified": positive,
        "retained": positive and proof,
        "abstained": abstained,
        "fallback_match": typed and truth["value"] == ACTIONS[q["op"]].fallback,
        "lost_proof": typed and not proof,
    }


def evaluate(task, raw, finish):
    case, _, _, side, _, mapping = task
    indices = [0, 1] if side is None else [side]
    sides = [side_score(case, i, mapping, raw, finish) for i in indices]
    if side is None:
        need(sum(s["supported"] for s in sides) <= 1, "masked proof ceiling")
        if case["kind"] == "switch":
            need(sum(s["typed"] for s in sides) <= 1, "masked switch ceiling")
    return sides

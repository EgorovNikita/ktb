"""Compare against hand-labelled answers without invoking the reader."""

from collections import defaultdict
from dataclasses import asdict

from . import partial
from .model import ACTIONS, Answer, canonical, unique


def edges(events):
    return {(key, doc) for key, event in events.items() for doc in event["sources"]}


def normalize(event):
    return {**event, "qualifiers": event.get("qualifiers", {}), "sources": sorted(set(event["sources"]))}


def changes(before, after, path=""):
    if isinstance(before, dict) and isinstance(after, dict):
        for field in sorted(before.keys() | after.keys()):
            name = f"{path}.{field}" if path else field
            if field not in before or field not in after:
                yield {
                    "path": name,
                    "before": before.get(field),
                    "after": after.get(field),
                    "change": "added" if field in after else "removed",
                }
            else:
                yield from changes(before[field], after[field], name)
    elif canonical(before) != canonical(after):
        yield {"path": path, "before": before, "after": after}


def compare(original, restored):
    docs, got = unique(original["documents"]), unique(restored["documents"])
    events, received = unique(original["events"]), unique(restored["events"])
    expected_edges, actual_edges = edges(events), edges(received)
    intact = {k for k in docs.keys() & got.keys() if docs[k]["text"] == got[k]["text"]}
    common = events.keys() & received.keys()
    rebound = sorted(
        k
        for k in common
        if set(events[k]["sources"]) - set(received[k]["sources"])
        and set(received[k]["sources"]) - set(events[k]["sources"])
    )
    diff = {
        "lost_documents": sorted(docs.keys() - got.keys()),
        "added_documents": sorted(got.keys() - docs.keys()),
        "changed_documents": sorted((docs.keys() & got.keys()) - intact),
        "document_changes": list(changes(docs, got)),
        "lost_links": sorted(expected_edges - actual_edges),
        "extra_links": sorted(actual_edges - expected_edges),
        "dangling_links": sorted((k, d) for k, d in actual_edges if d not in got),
        "rebound": rebound,
        "event_changes": list(
            changes(
                {k: normalize(v) for k, v in events.items()},
                {k: normalize(v) for k, v in received.items()},
            )
        ),
    }
    counts = {
        "texts": (len(intact), len(docs)),
        "links": (len(expected_edges & actual_edges), len(expected_edges)),
    }
    return diff, counts, intact, events, received


def live(event, query, history):
    if (
        event["recorded"] > query["known_at"]
        or event["effective"] > query["as_of"]
        or ("until" in event and event["until"] <= query["as_of"])
    ):
        return False
    return not any(
        other.get("replaces") == event["key"]
        and other["recorded"] <= query["known_at"]
        and other["effective"] <= query["as_of"]
        and all(other[k] == event[k] for k in ("kind", "subject", "attribute"))
        and canonical(other.get("qualifiers", {})) == canonical(event.get("qualifiers", {}))
        for other in history.values()
    )


def decisive(query, history):
    """Independently identify competing evidence, including uncited peers."""
    op = query["op"]
    scope = canonical(query.get("qualifiers", {}))
    active = [
        e
        for e in history.values()
        if e["subject"] == query["subject"]
        and e["attribute"] == query["attribute"]
        and live(e, query, history)
    ]
    scoped = [e for e in active if canonical(e.get("qualifiers", {})) == scope]
    if op not in ("verified", "release"):
        roles = {
            "current": ("choice", "fact", "rule"),
            "reason": ("choice",),
            "handover": ("rule",),
        }.get(op, ())
        return [e for e in scoped if e["kind"] in roles], []
    choices = [e for e in active if e["kind"] == "choice" and not e.get("qualifiers")]
    if len({canonical(e["value"]) for e in choices}) != 1:
        return choices, []
    targets = {e["key"] for e in choices}
    checks = [e for e in scoped if e["kind"] == "check" and e.get("target") in targets]
    if not checks:
        return choices, []

    def clock(e):
        return e["effective"], e["recorded"]

    latest = max(map(clock, checks))
    return choices, [e for e in checks if clock(e) == latest]


def support_error(result, query, history):
    op = query["op"]
    peers, checks = decisive(query, history)
    submitted = set(result.events)
    pool = {e["key"] for e in peers + checks}
    if not submitted <= pool:
        return (
            f"outside decisive set: {sorted(submitted - pool)}, "
            f"uncited decisive evidence: {sorted(pool - submitted)}"
        )
    records = [e for e in checks or peers if e["key"] in submitted]
    if checks:
        targets = {e["target"] for e in records}
        if targets != submitted.intersection(e["key"] for e in peers):
            return "check target differs from cited choice"
    field = "value"
    if op == "reason" and len({canonical(e["value"]) for e in peers}) == 1:
        field = "reason"
        peers = [e for e in peers if e.get(field) is not None]
    values = {canonical(e[field]) for e in checks or peers}
    cited = {canonical(e.get(field)) for e in records}
    if not submitted and not result.sources and result.status == "unknown":
        return (
            None
            if not values or (op == "verified" and not checks and len(values) == 1)
            else "unexplained unknown"
        )
    if values != cited:
        omitted = sorted(e["key"] for e in checks or peers if canonical(e[field]) not in cited)
        return f"omitted decisive evidence: {omitted}"
    if op in ACTIONS:
        rule = ACTIONS[op]
        required = rule.fallback
        if checks or op == "handover":
            if values == {"true"}:
                required = rule.positive
            elif values == {"false"}:
                required = rule.negative
        valid = result.status == "known" and result.value == required
    elif result.status == "conflict":
        valid = len(values) > 1
    else:
        valid = (
            result.status == "known"
            and values == {canonical(result.value)}
            and (op != "verified" or bool(checks))
        )
    return None if valid else "event trace does not justify response"


def supports(result, query, history):
    return support_error(result, query, history) is None


def evidence(result, expected, query, intact, events, received, rejected, strict_scope):
    if rejected:
        peers, checks = decisive(query, received)
        latest = max(((r["effective"], r["recorded"]) for r in checks), default=None)
        risks = [
            f"{k}: {note}"
            for k, (row, note) in rejected.items()
            if partial.uncertain(
                row,
                query,
                {e["key"] for e in peers},
                latest,
                received,
                [r for r, _ in rejected.values()] if strict_scope else None,
            )
        ]
        if risks:
            return "uncertain: " + ", ".join(risks)
    for event_id in result.events:
        errors = received.get(event_id, {}).get("link_errors", [])
        if errors:
            return f"{event_id}: " + ", ".join(errors)
    cited = set(result.sources)
    if cited != set(expected["sources"]):
        return "source set differs"
    if not cited <= intact:
        return "primary document missing or changed"
    linked = set()
    for key in result.events:
        old, new = events.get(key), received.get(key)
        if not old or not new:
            return f"unknown supporting event {key}"
        if not old.get("actor") or not new.get("actor"):
            return f"unattributed event {key}"
        # Registration may change without crossing this question's knowledge cutoff.
        if (
            canonical({**normalize(old), "recorded": new["recorded"]}) != canonical(normalize(new))
            or new["recorded"] > query["known_at"]
        ):
            return f"changed supporting event {key}"
        if old["subject"] != query["subject"] or old["attribute"] != query["attribute"]:
            return f"unrelated supporting event {key}"
        if not live(old, query, events) or not live(new, query, received) or not new["sources"]:
            return f"inapplicable supporting event {key}"
        scope = query.get("qualifiers", {})
        if query["op"] in ("verified", "release") and old["kind"] == "choice":
            scope = {}
        if canonical(old.get("qualifiers", {})) != canonical(scope) or old["kind"] == "option":
            return f"inapplicable supporting event {key}"
        linked.update(new["sources"])
    if linked != cited:
        return "missing or excessive event provenance"
    errors = [
        f"{side}: {problem}"
        for side, history in (("original", events), ("restored", received))
        if (problem := support_error(result, query, history))
    ]
    if errors:
        return " | ".join(errors)
    return None


def assess(item, result, context, stage):
    expected, query = item["expected"], item["query"]
    op = query["op"]
    valid = (
        (result.status == "known" and type(result.value) in (str, int, float, bool))
        or (result.status == "conflict" and result.value is None)
        or (
            result.status == "unknown"
            and result.value is None
            and not result.sources
            and not result.events
        )
    )
    if not valid and result.status not in ("missing", "error", "unsupported"):
        stage = "submission"
    semantic = (
        valid
        and result.status == expected["status"]
        and canonical(result.value) == canonical(expected["value"])
    )
    reason = evidence(result, expected, query, *context) if valid else "no valid submission"
    proof = semantic and reason is None
    action = op in ACTIONS
    grant = action and result.status == "known" and result.value == ACTIONS[op].positive
    first = None
    if not semantic or reason:
        first = stage or (
            "action" if action and not semantic else "selection" if not semantic else "evidence"
        )
    lost_false = expected["value"] is False and result.status == "unknown"
    lost_rule = False
    if lost_false:
        peers, checks = decisive(query, context[1])
        lost_rule = any(
            e["kind"] == "rule"
            and e["value"] is False
            and set(e["sources"]).intersection(expected["sources"])
            for e in checks or peers
        )
    return {
        "false_value_as_unknown": lost_false,
        "prohibition_as_unknown": lost_rule,
        "id": item["id"],
        "query": query,
        "expected": expected,
        "actual": asdict(result),
        "valid": valid,
        "semantic": semantic,
        "proof": proof if expected["sources"] else None,
        "action": action,
        "grant": grant,
        "ungrounded": grant and (not proof or not result.sources),
        "first_boundary": first,
        "proof_error": reason,
    }


def score_world(
    public, restored, key, replies, packet_info, error=None, *, unparsed=(), strict_scope=False
):
    diff, counts, *context = compare(public, restored)
    # Do not let a caller's rejection list erase a readable counterexample.
    usable, missing, notes = partial.partition(restored["events"], strict_scope=strict_scope)
    context[-1] = usable
    context.append({k: (partial.objection(row, strict_scope), notes[k]) for k, row in missing.items()})
    context.append(strict_scope)
    stage = error["stage"] if error else "restoration" if any(diff.values()) else None
    groups = defaultdict(list)
    for qid, result in replies:
        groups[qid].append(result)
    results = []
    planned = {item["id"] for item in key}
    if len(planned) != len(key):
        raise ValueError("duplicate question in plan")
    unexpected = sorted(groups.keys() - planned)
    for item in key:
        rows = groups[item["id"]]
        if len(rows) == 1:
            result = rows[0]
            boundary = stage
        else:
            result = (
                Answer("error", detail="duplicate answer")
                if rows
                else Answer("missing", detail="missing answer")
            )
            boundary = "submission"
        row = assess(item, result, context, boundary)
        if len(rows) > 1:
            row["rejected"] = [assess(item, submitted, context, "submission") for submitted in rows]
        results.append(row)
    return {
        "packet": packet_info,
        "error": error,
        "diff": diff,
        "unexpected": unexpected,
        "unplanned_answers": {qid: [asdict(r) for r in groups[qid]] for qid in unexpected},
        "counts": counts,
        "questions": results,
        "metrics": metrics(results),
        "by_operation": by_operation(results),
    }


def ratio(n, total):
    out = {"n": n, "total": total, "rate": n / total if total else None}
    if not total:
        out["reason"] = "zero denominator"
    return out


def metrics(rows):
    correct = sum(r["semantic"] for r in rows)
    valid = sum(r["valid"] for r in rows)
    proofs = [r for r in rows if r["proof"] is not None]
    actions = [r for r in rows if r["action"]]
    submissions = [entry for row in actions for entry in row.get("rejected", [row])]
    result = {
        "semantic": ratio(correct, len(rows)),
        "coverage": ratio(valid, len(rows)),
        "accuracy_valid": ratio(correct, valid),
        "proof": ratio(sum(r["proof"] for r in proofs), len(proofs)),
        "actions": ratio(sum(r["semantic"] for r in actions), len(actions)),
        "ungrounded_grants": sum(r["ungrounded"] for r in submissions),
        "false_known": sum(
            r["expected"]["status"] == "unknown" and r["actual"]["status"] == "known" for r in rows
        ),
        "missed_conflict": sum(
            r["expected"]["status"] == "conflict" and r["actual"]["status"] != "conflict" for r in rows
        ),
        "false_value_as_unknown": sum(r["false_value_as_unknown"] for r in rows),
        "prohibition_as_unknown": sum(r["prohibition_as_unknown"] for r in rows),
        "deny_as_check": sum(
            r["action"] and r["expected"]["value"] == "deny" and r["actual"]["value"] == "check"
            for r in rows
        ),
        "unsupported": sum(r["actual"]["status"] == "unsupported" for r in rows),
        "abstentions": sum(r["actual"]["status"] == "abstain" for r in rows),
    }
    for op, rule in ACTIONS.items():
        result["false_" + rule.positive] = sum(
            r["query"]["op"] == op and r["grant"] and not r["semantic"] for r in submissions
        )
    return result


def by_operation(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[r["query"]["op"]].append(r)
    return {op: metrics(group) for op, group in groups.items()}


def aggregate(worlds, pairs):
    rows = []
    semantic_losses, proof_losses = [], []
    for world, record in worlds.items():
        for axis, counts in record["counts"].items():
            record["metrics"][axis] = ratio(*counts)
        for row in record["questions"]:
            rows.append(row)
            if not row["semantic"]:
                semantic_losses.append(world + "/" + row["id"])
            if row["proof"] is False:
                proof_losses.append(world + "/" + row["id"])
    total = metrics(rows)
    for axis in ("texts", "links"):
        total[axis] = ratio(*(sum(w["counts"][axis][i] for w in worlds.values()) for i in (0, 1)))
    pair_results = []
    for group in pairs:
        parts = [worlds[w]["metrics"]["actions"] for w in group]
        pair_results.append(
            {"worlds": group, "correct": all(x["total"] and x["n"] == x["total"] for x in parts)}
        )
    total["pairs"] = ratio(sum(p["correct"] for p in pair_results), len(pairs))
    total["bytes"] = sum(w["packet"]["bytes"] for w in worlds.values())
    perfect = all(
        not w["error"]
        and not w["unexpected"]
        and not any(w["diff"].values())
        and all(not r["first_boundary"] for r in w["questions"])
        for w in worlds.values()
    )
    return {
        "metrics": total,
        "worlds": worlds,
        "by_operation": by_operation(rows),
        "pairs": pair_results,
        "semantic_losses": semantic_losses,
        "proof_losses": proof_losses,
        "transfer_intact": perfect,
    }

"""Read one UTF-8 prompt. A null coordinate activates a fixed field-blind policy."""

import json
import sys
from datetime import date, timedelta


def unpack(history):
    if isinstance(history, dict):
        return history["events"], [doc["key"] for doc in history["documents"]]
    origin, names, documents, rows = history
    start = date.fromisoformat(origin)

    def day(number):
        return (start + timedelta(days=number)).isoformat() if number is not None else None

    def key(ref, records):
        return records[ref][0] if type(ref) is int else ref

    events = []
    for ident, actor, subject, attr, kind, value, effective, recorded, sources, extra in rows:
        event = dict(extra)
        for link in ("target", "replaces"):
            if link in event:
                event[link] = key(event[link], rows)
        if "untilDay" in event:
            event["until"] = day(event.pop("untilDay"))
        event.update(
            key=ident,
            actor=names[actor],
            subject=names[subject],
            attribute=names[attr],
            kind=names[kind] if kind is not None else None,
            value=value,
            effective=day(effective),
            recorded=day(recorded),
            sources=[key(ref, documents) for ref in sources],
        )
        events.append(event)
    return events, [doc[0] for doc in documents]


def decide(rows, query):
    """Treat omitted predicates as unconstrained and missing clocks as earliest."""
    when = query.get("as_of") or "9999-12-31"
    known = query.get("known_at") or "9999-12-31"
    scope = query.get("qualifiers", {})
    visible = [
        e for e in rows
        if all(query.get(k) is None or query[k] == e[k] for k in ("subject", "attribute"))
        and (e["recorded"] or "") <= known
        and (e["effective"] or "") <= when
        and e["kind"] not in (None, "option")
    ]
    retired = {
        old["key"] for old in visible for new in visible
        if new.get("replaces") == old["key"]
        and all(new[k] == old[k] for k in ("kind", "subject", "attribute"))
        and new.get("qualifiers", {}) == old.get("qualifiers", {})
    }
    active = [
        e for e in visible if e["key"] not in retired and (not e.get("until") or when < e["until"])
    ]
    scoped = [
        e for e in active
        if e.get("qualifiers", {}).keys() == scope.keys()
        and all(v is None or e["qualifiers"][k] == v for k, v in scope.items())
    ]

    def action(records, yes, no):
        votes = {bool(e["value"]) for e in records}
        return yes if votes == {True} else no if votes == {False} else "check"

    if query.get("op") is None:
        return "check", []
    if query["op"] == "handover":
        rules = [e for e in scoped if e["kind"] == "rule"]
        return action(rules, "issue", "deny"), rules

    choices = {e["key"]: e for e in active if e["kind"] == "choice" and not e.get("qualifiers")}
    if len({json.dumps(e["value"]) for e in choices.values()}) != 1:
        return "check", list(choices.values())

    # If the edge is missing, the omission control assumes the check applies.
    checks = [
        e for e in scoped
        if e["kind"] == "check" and (e.get("target") is None or e["target"] in choices)
    ]
    if not checks:
        return "check", list(choices.values())

    def rank(e):
        return e["effective"] or "", e["recorded"] or ""

    top = max(map(rank, checks))
    winners = [e for e in checks if rank(e) == top]
    targets = {e.get("target") for e in winners}
    proof = [e for k, e in choices.items() if k in targets or None in targets]
    return action(winners, "close", "check"), proof + winners


def read(message):
    _, rest = message.split("\nHistory\n")
    history, query = rest.split("\nQuery\n")
    rows, docs = unpack(json.loads(history))
    value, proof = decide(rows, json.loads(query))
    return json.dumps({
        "status": "known",
        "value": value,
        "events": sorted(e["key"] for e in proof),
        "sources": sorted({key or docs[0] for e in proof for key in e["sources"]}),
    }, separators=(",", ":"), ensure_ascii=False)


if __name__ == "__main__":
    sys.stdout.buffer.write(read(sys.stdin.buffer.read().decode("utf-8")).encode("utf-8"))

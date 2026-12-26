"""One query, one restored history. All decisions are symbolic."""

from .model import ACTIONS, Answer, History, canonical, day


def supported(status, value, records):
    sources = {doc for e in records for doc in e.links.sources}
    return Answer(status, value, tuple(sorted(sources)), tuple(sorted(e.key for e in records)))


def resolve(records, *, reason=False):
    if not records:
        return Answer("unknown")
    values = {canonical(e.claim.value) for e in records}
    if len(values) > 1:
        return supported("conflict", None, records)
    if reason:
        records = [e for e in records if e.reason is not None]
        if not records:
            return Answer("unknown")
        if len({e.reason for e in records}) > 1:
            return supported("conflict", None, records)
        return supported("known", records[0].reason, records)
    return supported("known", records[0].claim.value, records)


def applicable(history, q):
    when = day(q["as_of"], "as_of")
    known = day(q["known_at"], "known_at")
    visible = [
        e
        for e in history.events.values()
        if e.claim.subject == q["subject"]
        and e.claim.attribute == q["attribute"]
        and e.recorded <= known
        and e.interval.effective <= when
        and e.kind != "option"
    ]
    # Even an expired successor retires its predecessor. Ignore unrelated scopes.
    retired = set()
    for e in visible:
        old = history.events.get(e.links.replaces)
        if old and old.kind == e.kind and canonical(old.claim.scope) == canonical(e.claim.scope):
            retired.add(old.key)
    return [e for e in visible if e.key not in retired and e.interval.active(when)]


def verification(active, scope):
    choices = [e for e in active if e.kind == "choice" and not e.claim.scope]
    choice = resolve(choices)
    if choice.status != "known":
        return choice, choices
    checks = [
        e
        for e in active
        if e.kind == "check" and e.links.target in choice.events and canonical(e.claim.scope) == scope
    ]
    if not checks:
        return Answer("unknown"), choices

    def clock(event):
        return event.interval.effective, event.recorded

    latest = max(map(clock, checks))
    checks = [e for e in checks if clock(e) == latest]
    used = [e for e in choices if any(c.links.target == e.key for c in checks)] + checks
    state = resolve(checks)
    return supported(state.status, state.value, used), used


def answer(history: History, query: dict) -> Answer:
    op = query["op"]
    if op not in ("current", "reason", "verified", *ACTIONS):
        return Answer("unsupported", detail=f"operation: {op}")
    active = applicable(history, query)
    scope = canonical(query.get("qualifiers", {}))
    if op in ("verified", "release"):
        state, used = verification(active, scope)
    else:
        kinds = {"current": ("choice", "fact", "rule"), "reason": ("choice",), "handover": ("rule",)}[op]
        used = [e for e in active if e.kind in kinds and canonical(e.claim.scope) == scope]
        state = resolve(used, reason=op == "reason")
    if op in ACTIONS:
        return supported("known", ACTIONS[op].decide(state), used)
    return state

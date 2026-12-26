"""Measure the exact transmitted dictionary, instructions and ordered data."""

from .schema import COMMON, SPECIFIC, line, loads, require, validate

DROP = {
    "full": (),
    "no_seen": ("seen",),
    "no_since": ("since",),
    "final": ("since", "seen"),
}


def dictionary(arm):
    require(type(arm) is str and arm in DROP)
    return {
        kind: sorted((COMMON - {"kind"} | extra) - (set(DROP[arm]) if kind == "revoke" else set()))
        for kind, extra in SPECIFIC.items()
    }


def instruction(arm):
    return {"format": "compat-message/1", "arm": arm, "fill_revoke": {k: 10 for k in DROP[arm]}}


def encode(history, arm):
    """One scope-free transmission before selecting any question."""
    validate(history)
    fields = dictionary(arm)
    data = [[r["kind"], *[r[k] for k in fields[r["kind"]]]] for r in history["facts"]]
    return (line(fields), line(instruction(arm)), line([history["protocol"], data]))


def decode(frames):
    """No original history, aliases, seed or question needed to reconstruct W."""
    require(type(frames) in (tuple, list) and len(frames) == 3)
    require(all(type(f) is bytes for f in frames))
    fields, rules, payload = map(loads, frames)
    require(type(rules) is dict)
    arm = rules.get("arm")
    require(frames[0] == line(dictionary(arm)) and frames[1] == line(instruction(arm)))
    require(type(payload) is list and len(payload) == 2 and frames[2] == line(payload))
    protocol, rows = payload
    require(type(rows) is list)
    facts = []
    for record in rows:
        require(type(record) is list and record and type(record[0]) is str and record[0] in fields)
        kind = record[0]
        require(len(record) == len(fields[kind]) + 1)
        fact = dict(zip(fields[kind], record[1:], strict=True), kind=kind)
        if kind == "revoke":
            fact.update(rules["fill_revoke"])
        facts.append(fact)
    history = dict(protocol=protocol, facts=facts)
    validate(history)
    return history

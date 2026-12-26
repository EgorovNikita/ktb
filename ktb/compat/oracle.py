"""Second path: fixed point of the rule relation and predicates over raw facts.

This module shares intake validation only. It never uses the reader's graph,
packet, selected support, version table, waiver index or status function.
"""

from .schema import line, validate_batch


def reference(history, query):
    validate_batch(history, [query])
    day = query["as_of"]
    rows = {
        f["id"]: f for f in history["facts"]
        if f["project"] in ("*", query["project"]) and f["since"] <= day
        and f["seen"] <= query["known_at"] and day < f.get("until", 2**53)
    }
    rules = {key: f for key, f in rows.items() if f["kind"] == "requires"}
    nodes = {query["root"]}
    while True:
        targets = {f["child"] for f in rules.values() if f["parent"] in nodes}
        if targets <= nodes:
            break
        nodes |= targets
    edges = {key for key, f in rules.items() if f["parent"] in nodes}
    reports = {key for key, f in rows.items() if f.get("component") in nodes}
    values = {n: {rows[k]["version"] for k in reports if rows[k]["component"] == n} for n in nodes}
    needed = {
        k for k in edges if len(values[rules[k]["child"]]) == 1
        and max(values[rules[k]["child"]]) < rules[k]["minimum"]
    }
    permits = {
        k for k, f in rows.items() if f.get("rule") in needed
        and f["accept"] in values[rules[f["rule"]]["child"]]
    }
    revoked = {k for k, f in rows.items() if f.get("waiver") in permits}
    active = permits - {rows[k]["waiver"] for k in revoked}
    violations = needed - {rows[k]["rule"] for k in active}
    evidence = edges | reports | permits | revoked
    citations = {rows[k]["source"] for k in evidence}
    local = query["local"]
    refuse = not local["reviewed"] or bool(citations.intersection(local["hidden"]))
    outcomes = (
        (refuse, "denied"),
        (any(len(v) > 1 for v in values.values()), "conflict"),
        (not all(values.values()), "unknown"),
        (violations, "block"),
        (True, "allow"),
    )
    return dict(qid=query["qid"], status=next(name for test, name in outcomes if test),
                evidence=[] if refuse else sorted(evidence), sources=[] if refuse else sorted(citations))


def audit(history, query, row):
    """Check exact types, source bindings, order and absence of surplus output."""
    expected = reference(history, query)
    if type(row) is not dict or row.keys() != expected.keys():
        raise ValueError("invalid answer shape")
    for field in ("evidence", "sources"):
        if type(row[field]) is not list or any(type(key) is not str for key in row[field]):
            raise ValueError("invalid citation")
    if type(row["qid"]) is not str or type(row["status"]) is not str:
        raise ValueError("invalid result type")
    if line(row) != line(expected):
        raise ValueError("answer differs from raw records")

"""One decoded vocabulary. No source, inverse dictionary, factors, grid or answer table."""

from ktb.necessity.reader import decide


def release(events, query):
    value, proof = decide(events, query)
    return {
        "status": "known",
        "value": value,
        "events": sorted(e["key"] for e in proof),
        "sources": sorted({key for e in proof for key in e["sources"]}),
    }


def empty(status):
    return {
        "status": status, "decision": None, "body": None, "value": None, "reason": None,
        "implementation": "unverified", "evidence": None,
        "decision_source": None, "evidence_source": None,
        "trace": {"records": [], "issue": status},
    }


def memory(events, query, reviewed, hidden):
    """Trusted local replay. Access affects citations only after resolution."""
    if not reviewed:
        return empty("unreviewed")
    visible = [
        e for e in events
        if e["subject"] == query["subject"] and e["attribute"] == query["attribute"]
        and e["effective"] <= query["as_of"] and e["recorded"] <= query["known_at"]
    ]
    choices = {e["key"]: e for e in visible if e["kind"] == "choice"}
    if not choices:
        return empty("unknown")
    if any("qualifiers" not in e for e in choices.values()):
        return empty("indeterminate")
    parents = {e["replaces"] for e in choices.values() if "replaces" in e}
    heads = choices.keys() - parents
    if len(heads) != 1 or not parents <= choices.keys():
        return empty("conflict")
    ident = heads.pop()
    if ident in hidden:
        return empty("source_unavailable")

    reply = empty("confirmed")
    trace = {"records": [ident], "issue": "absent"}
    reply.update(
        decision=ident, decision_source=choices[ident]["sources"][0],
        value=choices[ident]["value"], trace=trace,
    )
    top = []
    best = None
    for e in visible:
        if e.get("target") != ident or e.get("qualifiers") not in (None, {}, query["qualifiers"]):
            continue
        rank = e["effective"], e["recorded"]
        if best is None or rank > best:
            best, top = rank, [e]
        elif rank == best:
            top.append(e)
    if not top:
        return reply
    if any(not e.get("qualifiers") for e in top):
        trace["issue"] = "incomplete"
    elif len(top) > 1:
        trace["issue"] = "ambiguous"
    elif top[0]["key"] in hidden:
        trace["issue"] = "denied"
    else:
        evidence = top[0]
        trace["issue"] = None
        trace["records"].append(evidence["key"])
        reply.update(
            implementation="observed" if evidence["value"] else "mismatch",
            evidence=evidence["key"], evidence_source=evidence["sources"][0],
        )
    return reply

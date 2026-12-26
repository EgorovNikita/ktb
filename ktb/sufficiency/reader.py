"""Single-message reader. No role table, gold labels or alias inverses."""

import json
from datetime import date

from ktb.necessity.reader import decide, unpack


def restore(transfer):
    """Return one representative in the visible vocabulary, even after a loss."""
    header, payload = transfer.split("\nHistory\n")
    version, projection = header.splitlines()[0].split()
    if version != "KTB-009/1":
        raise ValueError("protocol")
    data = json.loads(payload)
    direct = isinstance(data, dict)
    if projection != "full":
        row = data["events"][0] if direct else data[3][0]
        key = "recorded" if direct else 7
        code = row[key]
        if projection == "drop" and code is None:
            day = 9
        elif projection == "cut10" and type(code) is bool:
            day = 9 if code else 11
        elif projection == "cut10_11" and type(code) is int and code in range(3):
            day = (9, 11, 12)[code]
        else:
            raise ValueError("unknown registration code")
        stamp = date(2025, 3, day)
        row[key] = stamp.isoformat() if direct else (stamp - date.fromisoformat(data[0])).days
    if direct:
        return data
    events, _ = unpack(data)
    return {"events": events, "documents": [{"key": k, "text": t} for k, t in data[2]]}


def memory(events, query):
    """Decision memory on two linked choices, reviewed and unrestricted."""
    visible = [
        e
        for e in events
        if e["effective"] <= query["as_of"]
        and e["recorded"] <= query["known_at"]
        and e["subject"] == query["subject"]
        and e["attribute"] == query["attribute"]
    ]
    choices = {e["key"]: e for e in visible if e["kind"] == "choice" and not e["qualifiers"]}
    prior = {e["replaces"] for e in choices.values() if "replaces" in e}
    heads = choices.keys() - prior
    reply = {
        "status": "conflict",
        "decision": None,
        "body": None,
        "value": None,
        "reason": None,
        "implementation": "unverified",
        "evidence": None,
        "decision_source": None,
        "evidence_source": None,
        "trace": {"records": [], "issue": "conflict"},
    }
    if not prior <= choices.keys() or len(heads) != 1:
        return reply
    head = choices[next(iter(heads))]
    reply.update(
        status="confirmed",
        decision=head["key"],
        value=head["value"],
        decision_source=head["sources"][0],
        trace={"records": [head["key"]], "issue": "absent"},
    )
    checks = [
        e
        for e in visible
        if e["kind"] == "check" and e["target"] == head["key"] and e["qualifiers"] == query["qualifiers"]
    ]
    if checks:

        def rank(e):
            return e["effective"], e["recorded"]

        latest = max(map(rank, checks))
        top = [e for e in checks if rank(e) == latest]
        if len(top) > 1:
            reply["trace"]["issue"] = "ambiguous"
        else:
            observation = top[0]
            reply.update(
                implementation="observed" if observation["value"] else "mismatch",
                evidence=observation["key"],
                evidence_source=observation["sources"][0],
                trace={"records": [head["key"], observation["key"]], "issue": None},
            )
    return reply


def read(message):
    transfer, request = message.split("\nTask\n")
    task, question = request.split("\nQuery\n")
    query = json.loads(question)
    profile = task.splitlines()[0]
    events = restore(transfer)["events"]
    if profile == "release":
        value, proof = decide(events, query)
        result = {
            "status": "known",
            "value": value,
            "events": sorted(e["key"] for e in proof),
            "sources": sorted({s for e in proof for s in e["sources"]}),
        }
    elif profile == "memory":
        result = memory(events, query)
    else:
        raise ValueError("unknown task")
    return json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

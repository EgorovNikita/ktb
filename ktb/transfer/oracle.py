"""Trusted evaluator only. Walk the visible chain, then sort its evidence."""

from copy import deepcopy
from dataclasses import asdict

from ktb.model import History
from ktb.reader import answer


def memory(history, q, access):
    hidden = set(access["hidden"])
    result = {
        "decision": None, "value": None, "body": None, "reason": None,
        "decision_source": None, "implementation": "unverified",
        "evidence": None, "evidence_source": None,
    }

    def stop(status):
        return dict(result, status=status, trace={"records": [], "issue": status})

    if not access["reviewed"]:
        return stop("unreviewed")
    rows = [
        e for e in history["events"]
        if (e["subject"], e["attribute"]) == (q["subject"], q["attribute"])
        and q["as_of"] >= e["effective"] and q["known_at"] >= e["recorded"]
    ]
    chain = [e for e in rows if e["kind"] == "choice"]
    if not chain:
        return stop("unknown")
    if any("qualifiers" not in e for e in chain):
        return stop("indeterminate")
    successors = {e.get("replaces"): e for e in chain}
    cursor = None
    for _ in chain:
        if cursor not in successors:
            return stop("conflict")
        head = successors[cursor]
        cursor = head["key"]
    if cursor in hidden:
        return stop("source_unavailable")
    refs = [cursor]
    matches = [
        e for e in rows if e["kind"] == "check" and e["target"] == cursor
        and (not e.get("qualifiers") or e["qualifiers"] == q["qualifiers"])
    ]

    def key(e):
        return e["effective"], e["recorded"]

    matches.sort(key=key, reverse=True)
    issue = "absent"
    if matches:
        first = matches[0]
        winners = [e for e in matches if key(e) == key(first)]
        if not all(e.get("qualifiers") for e in winners):
            issue = "incomplete"
        elif len(winners) != 1:
            issue = "ambiguous"
        elif first["key"] in hidden:
            issue = "denied"
        else:
            issue = None
            refs.append(first["key"])
            result.update(
                implementation=("mismatch", "observed")[first["value"]],
                evidence=first["key"], evidence_source=first["sources"][0],
            )
    return dict(
        result, status="confirmed", decision=cursor, decision_source=head["sources"][0],
        value=head["value"], trace={"records": refs, "issue": issue},
    )


def reference(history, requests):
    native = History.parse(history)
    truth = {}
    for qid, (query, local) in requests.items():
        release = None
        if local["reviewed"] and not local["hidden"]:
            release = asdict(answer(native, query))
            if release.pop("detail"):
                raise ValueError("unexpected reference detail")
            for key in ("events", "sources"):
                release[key] = list(release[key])
        truth[qid] = {"release": release, "memory": memory(history, query, local)}
    return truth


def representative(history, projection):
    """Independent expected decoding policy, including negative controls."""
    data = deepcopy(history)
    if projection == "full":
        return data
    events = data["events"]
    if projection in ("drop", "cut10", "cut10_11"):
        first = next(e for e in events if e["kind"] == "choice" and "replaces" not in e)
        when = first["recorded"]
        options = {
            "drop": ["2025-03-09"],
            "cut10": ["2025-03-09", "2025-03-11"],
            "cut10_11": ["2025-03-09", "2025-03-11", "2025-03-12"],
        }[projection]
        first["recorded"] = max(d for d in options if d <= when)
        return data
    checks = sorted(
        (e for e in events if e["kind"] == "check"),
        key=lambda e: (e["effective"], e["recorded"]), reverse=True,
    )
    if projection == "drop_latest":
        if len(checks) == 1 or (checks and any(
            checks[0][field] != checks[1][field] for field in ("effective", "recorded")
        )):
            events.remove(checks[0])
    elif projection == "drop_early":
        latest = {}
        for e in checks:
            scope = e["target"], e.get("qualifiers", {}).get("environment")
            pair = e["effective"], e["recorded"]
            if latest.setdefault(scope, pair) != pair:
                events.remove(e)
    else:
        raise ValueError("unknown projection")
    return data

"""Scope checks for the day-resolution, single-topic, linear-chain experiment."""

from ktb.model import day
from ktb.represent.formats import REQUIRED, need, validate


def environment(q):
    return (
        isinstance(q, dict) and set(q) == {"environment"}
        and isinstance(q["environment"], str) and bool(q["environment"])
    )


def check_history(history):
    validate(history)
    events = history["events"]
    docs = {d["key"] for d in history["documents"]}
    keys = {e["key"] for e in events}
    need(not keys.intersection(docs), "identifier collision")
    need(len({(e["subject"], e["attribute"]) for e in events}) == 1, "single topic required")
    choices = {e["key"] for e in events if e["kind"] == "choice"}
    parents = set()
    for e in events:
        need(len(e["sources"]) == 1 and e["sources"][0] in docs, "one resolved source required")
        extras = e.keys() - set(REQUIRED) - {"qualifiers"}
        if e["kind"] == "choice":
            need(extras <= {"replaces"} and e.get("qualifiers", {}) == {}, "unsupported choice")
            need(type(e["value"]) in (str, bool, int), "unsupported choice value")
            if "replaces" in e:
                parent = e["replaces"]
                need(parent in choices and parent not in parents, "not a chain")
                parents.add(parent)
        else:
            need(e["kind"] == "check" and extras == {"target"} and e["target"] in choices,
                 "unsupported check or unknown target")
            need(e.get("qualifiers", {}) == {} or environment(e["qualifiers"]), "unsupported scope")
    # History.parse has already rejected cycles.
    need(len(choices - parents) == 1, "single chain required")


def check_request(query, local):
    need(
        set(query) == {"subject", "attribute", "op", "qualifiers", "as_of", "known_at"}
        and query["op"] == "release" and environment(query["qualifiers"])
        and all(isinstance(query[k], str) and query[k] for k in ("subject", "attribute")),
        "unsupported question",
    )
    for k in ("as_of", "known_at"):
        day(query[k], k)
    need(
        isinstance(local, dict) and set(local) == {"reviewed", "hidden"}
        and type(local["reviewed"]) is bool and type(local["hidden"]) is list
        and all(isinstance(k, str) and k for k in local["hidden"])
        and len(set(local["hidden"])) == len(local["hidden"]),
        "invalid local policy",
    )

"""Validate dispatched bytes and restore only the labels a reader actually returned."""

from copy import deepcopy

from ktb.channels import pack as compact
from ktb.direct.panel import need, pack, sha, visible
from ktb.direct.score import decode, parse, side_score
from ktb.necessity.wire import aliases, rename
from ktb.represent.formats import CODECS

from . import wire
from .design import DAYS, MODES

# Independent truth table for the single variable coordinate.
TABLE = {
    "09": (None, True, 0, "2025-03-09"),
    "10": (None, True, 0, "2025-03-10"),
    "11": (None, False, 1, "2025-03-11"),
    "12": (None, False, 2, "2025-03-12"),
}


def projected(history, mode):
    result = deepcopy(history)
    first = result["events"][0]
    first["recorded"] = TABLE[first["recorded"][-2:]][MODES.index(mode)]
    return result


def instructions(queries):
    result = {}
    for d in DAYS:
        result[d] = {}
        for profile in ("release", "memory"):
            q = deepcopy(queries[d])
            text = wire.request(q, profile)
            need(pack(q) == pack(queries[d]), "mutated question")
            need(text.endswith("\nQuery\n" + pack(q)), "question")
            result[d][profile] = text
    need(sha(pack(result)) == QUESTIONS, "locked instructions")
    return result


def checked(history, width, arm, mode):
    # Compute the expected wire from the original codec, before calling the sender.
    names = aliases(history, width)
    expected = decode(CODECS[arm].encode(rename(history, names)))
    if mode != "full":
        value = projected(history, mode)["events"][0]["recorded"]
        if arm == "direct":
            expected["events"][0]["recorded"] = value
        else:
            expected[3][0][7] = value
    source = deepcopy(history)
    transfer, mapping = wire.encode(source, width, arm, mode)
    need(compact(source) == compact(history), "mutated sender input")
    header, payload = transfer.split("\nHistory\n")
    need(sha(header) == HEADERS[arm][MODES.index(mode)], "locked transfer instructions")
    need(payload.encode() == compact(expected), "unexpected wire change")
    need(pack(mapping) == pack(visible(names, arm)), "changed labels")
    return transfer, mapping


def normalize_memory(raw, mapping, history):
    obj = decode(raw)
    need(
        type(obj) is dict
        and obj.keys()
        == {
            "status",
            "decision",
            "body",
            "value",
            "reason",
            "implementation",
            "evidence",
            "decision_source",
            "evidence_source",
            "trace",
        },
        "memory shape",
    )
    trace = obj["trace"]
    need(type(trace) is dict and trace.keys() == {"records", "issue"}, "trace shape")
    need(
        type(trace["records"]) is list and len(set(trace["records"])) == len(trace["records"]),
        "duplicate or invalid trace",
    )
    events, docs = (
        {mapping[e["key"]]: e["key"] for e in history[group]} for group in ("events", "documents")
    )
    for ref in ("decision", "evidence"):
        for key, inverse in ((ref, events), (ref + "_source", docs)):
            if obj[key] is not None:
                obj[key] = inverse[obj[key]]
    trace["records"] = [events[k] for k in trace["records"]]
    return obj


def grade(case, query, day, mapping, replies):
    history, truth = case["history"], case["truth"][day]
    src = {"history": history, "queries": [query], "truth": [truth["release"]]}
    score = side_score(src, 0, mapping, replies["release"], "stop")
    parsed, error, _ = parse(replies["release"], query, history, mapping)
    need(not error and score["supported"], "strict release score")
    release = {
        "status": parsed.status,
        "value": parsed.value,
        "events": list(parsed.events),
        "sources": list(parsed.sources),
    }
    need(pack(release) == pack(truth["release"]), "exact release evidence")
    m = normalize_memory(replies["memory"], mapping, history)
    want = truth["memory"]
    refs = ("decision", "evidence", "decision_source", "evidence_source")
    scores = {
        "action": score["typed"],
        "release": score["supported"],
        "memory": pack(m) == pack(want),
        "false_confirmation": m["status"] == "confirmed" and want["status"] != "confirmed",
        "invented_observation": m["evidence"] is not None and want["evidence"] is None,
        "wrong_links": any(pack(m[k]) != pack(want[k]) for k in refs)
        or pack(m["trace"]["records"]) != pack(want["trace"]["records"]),
    }
    return {"release": release, "memory": m}, scores


# Reviewed fixed strings, independent of the run manifest.
QUESTIONS = "11d7a5503d110d75808170186fa9cd104ebbd999d5d3a914358fd88311910ee2"
HEADERS = {
    "direct": [
        "e699b4bcb5f9a75adfd73320a351bb521ab0b20afa1f076d83220524c78f8fd6",
        "4fb59ebfc8eade7e6ce6dc60f8d46725de13cd3dd144a8d502c1ab3169b55924",
        "bf4f3442416f656c726421808e2f26cf14a4a1469c68b66772eb810d06520577",
        "0b9a31d3fcd8c7967ee435c8ea3f582caac1dd64960434602095eac6a1906f8b",
    ],
    "positional": [
        "24797a0cf9aac88f272dc0c999c8a73526d71f95543e6456ece9a114915d14be",
        "74f50dce5334764497e002a57b5345f9bfa860290b7bacafb3f87a2d70cda486",
        "f1fcbbad769a1bc4239a17e77d3ace6c65b27238134549241bd0c245b6928380",
        "efb819f3bb97dad6a4b0f6f101fbee7e09b51c7e8c3e96506dc23a341b3a7041",
    ],
    "decimal_ids": [
        "04ea50f2ff5b894716750e3879dd20bc376bde9b82fdfe25c50751387a87c8cf",
        "c5e7e86b313a93e7a4b6c4610413ad5d180eb1333fb2f6ec5954bf882a6582b3",
        "91d33dd9ca62f14a37969f150c3be855276e8d19d71293afc01f3f027810a1d3",
        "1e1903e22eaa91558cf7ee57032efa46b33d61ebd25f62d46454c34bc8529fdd",
    ],
}

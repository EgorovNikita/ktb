"""Two falsifiable diagnostics outside the primary KTB score."""

import json

from ktb.model import canonical
from review.fixtures import read

from .formats import CODECS, need
from .measure import sha


def masked():
    # Keep one stable decision and one switch, with independently derived,
    # nonempty citations. The policy sees only the complete masked request.
    ledger = {}
    result = {}
    for pair in json.loads(read("public-005/observations.json")):
        kind = pair["status"]
        if pair["series"] != "development" or kind in result:
            continue
        required = pair["required"]
        if not any(r["value"] == "check" for r in required):
            continue
        wires = []
        for lane in pair["inputs"]:
            query = dict(lane["stock"]["query"])
            del query[pair["axis"]]
            request = {
                "instruction": "Return a typed decision with event and source IDs.",
                "history": None,
                "query": query,
            }
            wires.append(canonical(request).encode())
        need(wires[0] == wires[1], "unequal masked inputs")

        def accepts(answer, truth):
            return canonical(answer) == canonical(truth)

        for i, truth in enumerate(required):
            peer = required[1 - i]
            swapped = dict(truth, events=peer["events"], sources=peer["sources"])
            need(
                not accepts(swapped, truth) and truth["sources"] != peer["sources"], "compatible proofs"
            )
        outputs = []
        for wire in wires:
            key = ("always_check", wire)
            if key not in ledger:
                ledger[key] = {
                    "status": "known",
                    "value": "check",
                    "events": [],
                    "sources": [],
                    "detail": "",
                }
            outputs.append(ledger[key])
        exact = sum(
            a["value"] == t["value"] and a["status"] == t["status"]
            for a, t in zip(outputs, required, strict=True)
        )
        supported = sum(accepts(a, t) for a, t in zip(outputs, required, strict=True))
        need(supported <= 1 and exact == (1 if kind == "switch" else 2), "masked ceiling")
        result[kind] = {
            "input_sha256": sha(wires[0]),
            "exact": exact,
            "supported": supported,
            "questions": 2,
            "rejected_swaps": 2,
            "dispatches": 1,
        }
    need(len(ledger) == len(result) == 2, "masked pair inventory")
    return result


def detail():
    query = {"operation": "read_option", "key": "option"}
    answers = [
        {"value": True, "source": "receipt", "text": "Option recorded."},
        {"value": "true", "source": "receipt", "text": "Option recorded."},
    ]

    def lookup(view, request):
        events = {e["key"]: e for e in view["events"]}
        if request["key"] not in events:
            return None
        e = events[request["key"]]
        (doc,) = e["sources"]
        return {
            "source": doc,
            "value": e["value"],
            "text": next(d["text"] for d in view["documents"] if d["key"] == doc),
        }

    result = {}
    for name in ("direct", "no_options"):
        ledger = {}
        hits = 0
        for value, truth in zip((True, "true"), answers, strict=True):
            src = {
                "events": [
                    {
                        "key": "option",
                        "actor": "a",
                        "subject": "case",
                        "attribute": "enabled",
                        "kind": "option",
                        "value": value,
                        "effective": "2024-01-01",
                        "recorded": "2024-01-02",
                        "sources": ["receipt"],
                    }
                ],
                "documents": [{"key": "receipt", "text": "Option recorded."}],
            }
            _, text, decoded = CODECS[name].send(src)
            key = (text, canonical(query))
            if key not in ledger:
                ledger[key] = lookup(decoded, query)
            hits += canonical(ledger[key]) == canonical(truth)
        need((hits, len(ledger)) == ((2, 2) if name == "direct" else (0, 1)), "option retrieval")
        result[name] = {
            "supported": hits,
            "questions": 2,
            "collision": len(ledger) == 1,
            "distinct_inputs": len(ledger),
        }
    return result

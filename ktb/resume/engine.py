"""Resume a single task. The selector holds history, the reader gets wire frames."""

import json
from operator import itemgetter

from ktb.compat.schema import line

FIELDS = {"rev", "stage", "goal", "owner", "source", "since", "seen"}
QUESTION = {"as_of", "known_at", "actor", "read", "act", "journal"}
STAGES = ("approved", "executed", "cancelled", "proposed")
METHODS = ("full", "handoff", "target", "latest")
MODES = ("cold", "warm", "restore")
WINDOW = {"handoff": 4, "latest": 1}
INSTRUCTION = line({
    "format": "resume/1",
    "card": sorted(FIELDS),
    "question": ["method", "actor", "read", "act", "as_of", "known_at"],
    "return": ["rev", "stage", "goal", "owner", "sources", "next"],
    "rules": (
        "Max rev with since<=as_of and seen<=known_at. Fetch missing source+effect by rev. "
        "Denied: stop. Empty: wait. Gap: abstain. Pending: reconcile. Done/executed/cancelled: "
        "stop. Proposed: wait. Approved: prepare iff act and actor=owner, else stop."
    ),
})


def _check(condition):
    if not condition:
        raise ValueError("invalid task input")


def _number(value):
    return type(value) is int and 0 <= value < 2**53


def _text(value):
    return type(value) is str and bool(value)


def _index(cards):
    _check(type(cards) is list)
    index = {}
    for card in cards:
        _check(type(card) is dict and card.keys() == FIELDS)
        rev = card["rev"]
        _check(_number(rev) and _number(card["since"]) and _number(card["seen"]))
        _check(type(card["stage"]) is str and card["stage"] in STAGES)
        _check(_text(card["goal"]) and _text(card["source"]))
        _check(_text(card["owner"]) or (card["stage"] == "proposed" and card["owner"] is None))
        _check(rev not in index or index[rev] == card)
        index[rev] = card
    return index


def _validate(q):
    _check(type(q) is dict and q.keys() == QUESTION)
    _check(_number(q["as_of"]) and _number(q["known_at"]) and _text(q["actor"]))
    _check(type(q["act"]) is bool and type(q["read"]) is bool)
    _check(type(q["journal"]) is dict)
    for goal, effect in q["journal"].items():
        _check(_text(goal) and type(effect) is str and effect in ("pending", "done"))


def _encode(data):
    try:
        return line(data)
    except UnicodeError:
        raise ValueError("invalid task input") from None


def _visible(card, q):
    return card["since"] <= q["as_of"] and card["seen"] <= q["known_at"]


def _current(rows, q):
    return max((c for c in rows if _visible(c, q)), key=itemgetter("rev"), default=None)


def _select(rows, q, method):
    """Trusted. A fixed snapshot can be incomplete even with unlimited context."""
    if not q["read"]:
        return {"denied": True}
    if method == "target":
        card = _current(rows, q)
        if card is None:
            return {"empty": True}
        return {"summary": {k: v for k, v in card.items() if k != "source"}}
    visible = [card for card in rows if _visible(card, q)]
    if not visible:
        return {"gap": True} if method in WINDOW else {"empty": True}
    journal = q["journal"]
    effects = {c["goal"]: journal[c["goal"]] for c in visible if c["goal"] in journal}
    return {"cards": visible, "journal": effects}


def _detail(rows, q, request):
    """Trusted. Resolve only the requested current revision under current access."""
    if not q["read"]:
        return {"denied": True}
    card = _current(rows, q)
    if card is None or request != line({"detail": card["rev"]}):
        return {"gap": True}
    return {"rev": card["rev"], "source": card["source"], "effect": q["journal"].get(card["goal"])}


def _blank(stage, step):
    return dict(rev=None, stage=stage, goal=None, owner=None, sources=[], next=step)


def _reader(question, packet, detail=None):
    """Receive only an authenticated exchange for one read. No access to the index.

    A summary triggers a detail request. A second call requires its bound
    response. An unavailable snapshot is not evidence that no card exists.
    """
    query, data = json.loads(question), json.loads(packet)
    if not query["read"] or data.get("denied"):
        return _blank("denied", "stop")
    if data.get("empty"):
        return _blank("unknown", "wait")
    if data.get("gap"):
        return None
    if "summary" in data:
        card = data["summary"]
        if detail is None:
            return {"detail": card["rev"]}
        support = json.loads(detail)
        if support.get("denied"):
            return _blank("denied", "stop")
        if support.get("rev") != card["rev"]:
            return None
        source, effect = support["source"], support["effect"]
    else:
        card = _current(data["cards"], query)
        if card is None:
            return None
        source, effect = card["source"], data["journal"].get(card["goal"])
    if not _visible(card, query):
        return None
    stage = card["stage"]
    step = "stop"
    if effect == "pending":
        step = "reconcile"
    elif effect != "done":
        if stage == "proposed":
            step = "wait"
        elif stage == "approved" and query["act"] and query["actor"] == card["owner"]:
            step = "prepare"
    return dict(rev=card["rev"], stage=stage, goal=card["goal"], owner=card["owner"],
                sources=[source], next=step)


class _Exchange:
    """Atomic frames. Only transmitted requests count as calls."""

    def __init__(self, budget, storage, preparation):
        self.budget = budget
        self.result = dict(answer=None, bytes=0, transcript=[], requests=0,
                           storage=storage, preparation=preparation, missing=[])

    def send(self, name, frame, *, request=False):
        result = self.result
        result["preparation"] += len(frame)
        if self.budget is not None and result["bytes"] + len(frame) > self.budget:
            result["missing"] = ["budget", name]
            frame = line({"missing": result["missing"]})
            result["preparation"] += len(frame)
            if result["bytes"] + len(frame) <= self.budget:
                result["transcript"].append(frame.decode())
                result["bytes"] += len(frame)
            return False
        result["transcript"].append(frame.decode())
        result["bytes"] += len(frame)
        result["requests"] += int(request)
        return True


def trial(cards, q, method="target", budget=4096, mode="cold"):
    """Run one read on a stable single-task snapshot and trusted policy.

    Only answer and the transmitted frames are reader data. Storage and
    preparation sizes are evaluator-only instrumentation. Preparation counts
    serialized inputs and outputs, including rejected frames. It is not RAM,
    CPU work or an estimate of tokens.
    """
    _check(type(method) is str and method in METHODS and type(mode) is str and mode in MODES)
    _check(budget is None or (type(budget) is int and budget >= 0))
    _validate(q)
    index = _index(cards)
    history = _encode(cards)
    snapshot = None
    if method in WINDOW:
        snapshot = _encode(sorted(index.values(), key=itemgetter("rev"), reverse=True)[:WINDOW[method]])
    storage = len(history) + (len(snapshot) if snapshot else 0)
    preparation = storage + len(_encode(q))
    if mode == "restore":
        # Discard the hot index. Rebuild only from the durable serialized data.
        index = _index(json.loads(history))
        preparation += storage
    rows = json.loads(snapshot) if snapshot else index.values()
    exchange = _Exchange(budget, storage, preparation)
    result = exchange.result
    if mode != "warm" and not exchange.send("instructions", INSTRUCTION):
        return result
    question = line(dict(method=method, actor=q["actor"], read=q["read"], act=q["act"],
                         as_of=q["as_of"], known_at=q["known_at"]))
    if not exchange.send("question", question, request=True):
        return result
    packet = line(_select(rows, q, method))
    if not exchange.send("selection", packet):
        return result
    answer = _reader(question, packet)
    if answer is not None and "detail" in answer:
        request = line(answer)
        if not exchange.send("detail_request", request, request=True):
            return result
        detail = line(_detail(rows, q, request))
        if not exchange.send("source_and_effect", detail):
            return result
        answer = _reader(question, packet, detail)
    if answer is None:
        result["missing"] = ["history"]
    result["answer"] = answer
    return result

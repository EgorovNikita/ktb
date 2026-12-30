"""Sequential, single-task reading with live policy at each observation."""

from bisect import bisect_right
from operator import itemgetter

from ktb.compat.schema import WORD, line, loads
from ktb.resume import engine

METHODS = ("target", "full", "handoff", "index")
EXTRA = {"hidden", "now", "until"}


def _require(ok):
    if not ok:
        raise ValueError("invalid continuation")


def _name(value):
    _require(type(value) is str and WORD.fullmatch(value))


def _lookup(cards, effective, known):
    """Prefix maxima in seen order over a Fenwick tree of effective dates."""
    dates = sorted({c["since"] for c in cards})
    tree = [[] for _ in range(len(dates) + 1)]
    for card in sorted(cards, key=itemgetter("seen")):
        i = bisect_right(dates, card["since"])
        while i < len(tree):
            bucket = tree[i]
            if not bucket or card["rev"] > bucket[-1][1]:
                bucket.append((card["seen"], card["rev"]))
            i += i & -i
    i = bisect_right(dates, effective)
    best = 0
    while i:
        bucket = tree[i]
        end = bisect_right(bucket, known, key=itemgetter(0))
        if end:
            best = max(best, bucket[end - 1][1])
        i -= i & -i
    return best, len(line([dates, tree]))


def _indexed(cards, q, budget, mode):
    history = line(cards)
    if mode == "restore":
        cards = loads(history)
    by_rev = engine._index(cards)
    rev, scratch = _lookup(cards, q["as_of"], q["known_at"])
    prepared = len(history) * (1 + (mode == "restore")) + len(line(q)) + scratch
    wire = engine._Exchange(budget, len(history), prepared)
    result = wire.result
    if mode != "warm" and not wire.send("instructions", engine.INSTRUCTION):
        return result
    question = line(dict(method="index", **{k: v for k, v in q.items() if k != "journal"}))
    if not wire.send("question", question, request=True):
        return result
    # Send just the winner and that goal's receipt in the existing cards format.
    packet = line(engine._select([by_rev[rev]] if rev else [], q, "full"))
    if wire.send("selection", packet):
        result["answer"] = engine._reader(question, packet)
    return result


def _gate(cards, q):
    """One trusted, stable snapshot for selection and any detail request."""
    _require(type(q) is dict and q.keys() == engine.QUESTION | EXTRA)
    query = {key: q[key] for key in engine.QUESTION}
    engine._validate(query)
    _name(query["actor"])
    for goal in query["journal"]:
        _name(goal)
    _require(engine._number(q["now"]) and engine._number(q["until"]))
    _require(max(query["known_at"], query["as_of"]) <= q["now"])
    _require(type(q["hidden"]) is list)
    for source in q["hidden"]:
        _name(source)
    hidden = set(q["hidden"])
    engine._index(cards)
    for card in cards:
        _require(card["rev"] > 0 and card["seen"] <= q["now"])
        for key in ("owner", "source", "goal"):
            if key != "owner" or card[key] is not None:
                _name(card[key])
    if hidden:
        current = engine._current(cards, query)
        if current and not hidden.isdisjoint(current.values()):
            query["read"] = False  # Never fall back to a superseded approval.
        cards = [c for c in cards if hidden.isdisjoint(c.values())]
    query["act"] &= q["now"] < q["until"]
    return cards, query


class Session:
    """Trusted holder. Supply a complete published prefix and fresh policy every time."""

    def __init__(self, method="target", budget=1024):
        _require(method in METHODS and (budget is None or engine._number(budget)))
        self.method = method
        self.budget = budget
        self._schema = None

    def read(self, cards, query, *, restart=False):
        _require(type(restart) is bool)
        mode = "restore" if restart else ("warm" if self._schema else "cold")
        if restart:
            self._schema = None
        prefix, q = _gate(cards, query)
        # The question itself names the actor. Never send a protected alias.
        _require(q["actor"] not in query["hidden"])
        if self.method == "index":
            row = _indexed(prefix, q, self.budget, mode)
        else:
            row = engine.trial(prefix, q, self.method, self.budget, mode)
        if row["transcript"] and row["transcript"][0].encode() == engine.INSTRUCTION:
            self._schema = engine.INSTRUCTION
        # The holder keeps the complete original, even when some sources are hidden.
        durable = len(line(cards))
        if cards is not prefix:
            row["storage"] += durable - len(line(prefix))
        row["preparation"] += durable + len(line(query))
        return dict(mode=mode, **row)

"""Tokenize complete messages. Reuse counts only, never amortize across histories."""

from ktb.represent.measure import chunk

from . import wire
from .measure import profiles

UNITS = ("bytes", "o200k_base", "cl100k_base")


def plus(left, right, n=1):
    return {k: left[k] + n * right[k] for k in UNITS}


def totals(values):
    result = dict.fromkeys(UNITS, 0)
    for value in values:
        result = plus(result, value)
    return result


def compare(transfers, questions, families, matrix):
    frames = {
        qid: {
            task: wire.request(row["query"], task)
            for task in ("release", "memory")
            if task == "memory" or (row["reviewed"] and not row["hidden"])
        } for qid, row in questions.items()
    }
    texts = dict.fromkeys(msg for tasks in frames.values() for msg in tasks.values())
    for batch in transfers:
        for msg in batch:
            texts[msg] = None
            if wire.DICTIONARY in msg:
                texts[msg.partition(wire.DICTIONARY)[0]] = None
    counts = chunk(list(texts))
    costs = {
        msg: {"bytes": len(msg.encode()), **{unit: values[i] for unit, values in counts.items()}}
        for i, msg in enumerate(texts)
    }
    ledger = []
    for batch in transfers:
        history = [costs[msg] for msg in batch]
        before = [costs[msg.partition(wire.DICTIONARY)[0]] for msg in batch]
        ledger.append({
            "history": history, "total": totals(history),
            "dictionary_delta": plus(totals(history), totals(before), -1),
        })
    for row in matrix:
        # Never rank a lossy or operationally failed alternative.
        if not row["feasible"]:
            continue
        required = dict(profiles(families[row["family"]], questions))[row["profile"]]
        once = ledger[row["batch"]]["total"]
        queries = totals(costs[frames[q][t]] for q, t in required)
        combined = plus(once, queries, row["n"])
        row["cost"] = {
            "history_once": once, "requests_per_history": queries,
            "requests": len(required) * row["n"], "total": combined,
            "resend_per_request": plus(combined, once, max(0, len(required) - 1)),
        }
    return {
        "batches": ledger,
        "requests": {
            q: {task: {"text": msg, **costs[msg]} for task, msg in tasks.items()}
            for q, tasks in frames.items()
        },
    }

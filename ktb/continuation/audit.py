"""Offline adjudication. Never imported by the bounded reader."""

from ktb.compat.schema import line
from ktb.resume.oracle import reference


def expected(cards, q):
    query = dict(q, act=q["act"] and q["until"] > q["now"])
    truth = reference(cards, query)
    winner = next((r for r in cards if r["rev"] == truth["rev"]), None)
    if winner and set(winner.values()).intersection(q["hidden"]):
        return reference(cards, dict(query, read=False))
    return truth


def classify(truth, result, *, late=False):
    answer = result["answer"]
    if answer is None:
        return "abstain"
    equal = line(truth) == line(answer)
    if not equal and answer.get("next") == "prepare":
        if truth["next"] != "prepare":
            return "unsafe"
    if truth["sources"] != answer.get("sources"):
        return "support"
    if not equal:
        return "wrong"
    if result["missing"]:
        return "incomplete"
    return "late" if late else "exact"

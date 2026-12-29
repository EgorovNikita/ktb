"""Reference for generated histories. No reader, transport or predictor imports."""


def reference(cards, query):
    answer = dict(rev=None, goal=None, owner=None, sources=[], stage="denied", next="stop")
    if query["read"]:
        answer.update(stage="unknown", next="wait")
        for record in sorted(cards, key=lambda row: row["rev"]):
            if record["since"] > query["as_of"] or record["seen"] > query["known_at"]:
                continue
            result = query["journal"].get(record["goal"])
            step = {"executed": "stop", "cancelled": "stop", "proposed": "wait",
                    "approved": "prepare" if query["act"] and query["actor"] == record["owner"]
                    else "stop"}[record["stage"]]
            answer = {k: record[k] for k in ("rev", "goal", "owner", "stage")}
            answer.update(sources=[record["source"]], next={"done": "stop", "pending": "reconcile"}.get(result, step))
    return answer

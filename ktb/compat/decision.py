"""Traverse the visible installation in trusted scope. Answer from admitted support."""

from collections import defaultdict

from .schema import require, validate_batch, validate_packet


def prepare(history, query):
    """Trusted operation. Raw histories and hidden labels stay on this side."""
    validate_batch(history, [query])
    denial = {"qid": query["qid"], "denied": True}
    if not query["local"]["reviewed"]:
        return denial

    outgoing, versions = defaultdict(list), defaultdict(list)
    exceptions, withdrawals = {}, {}
    effective = query["as_of"]
    for row in history["facts"]:
        if row["since"] > effective or row["seen"] > query["known_at"]:
            continue
        if row["kind"] == "requires":
            outgoing[row["parent"]].append(row)
        elif row["project"] == query["project"]:
            if row["kind"] == "version":
                versions[row["component"]].append(row)
            elif row["kind"] == "waiver" and effective < row["until"]:
                exceptions[row["rule"]] = row
            elif row["kind"] == "revoke":
                withdrawals[row["waiver"]] = row

    support = []
    visited, stack = set(), [query["root"]]
    while stack:
        node = stack.pop()
        if node in visited:
            continue
        visited.add(node)
        support.extend(versions[node])
        for edge in outgoing[node]:
            support.append(edge)
            child = edge["child"]
            stack.append(child)
            waiver = exceptions.get(edge["id"])
            if waiver is None or waiver["accept"] >= edge["minimum"]:
                continue
            if {r["version"] for r in versions[child]} != {waiver["accept"]}:
                continue
            support.append(waiver)
            if waiver["id"] in withdrawals:
                support.append(withdrawals[waiver["id"]])
    if not set(query["local"]["hidden"]).isdisjoint(r["source"] for r in support):
        return denial
    return {"qid": query["qid"], "root": query["root"], "support": [r.copy() for r in support]}


def answer(packet):
    """Consume only a packet prepared by the trusted gate for this read."""
    validate_packet(packet)
    result = {"qid": packet["qid"], "status": "denied", "evidence": [], "sources": []}
    if packet.get("denied"):
        return result
    support = packet["support"]
    installed = defaultdict(set)
    reached = {packet["root"]}
    rules, waivers, revoked = [], {}, set()
    for item in support:
        if item["kind"] == "version":
            installed[item["component"]].add(item["version"])
        elif item["kind"] == "requires":
            rules.append(item)
            reached.add(item["child"])
        elif item["kind"] == "waiver":
            waivers[item["rule"]] = item
        else:
            revoked.add(item["waiver"])
    for edge in rules:
        waiver = waivers.get(edge["id"])
        if waiver is not None:
            require(waiver["accept"] < edge["minimum"])
            require(installed.get(edge["child"]) == {waiver["accept"]})
    if any(len(values) > 1 for values in installed.values()):
        status = "conflict"
    elif reached - installed.keys():
        status = "unknown"
    else:
        waived = {rule for rule, item in waivers.items() if item["id"] not in revoked}
        blocked = any(
            edge["id"] not in waived and min(installed[edge["child"]]) < edge["minimum"]
            for edge in rules
        )
        status = "block" if blocked else "allow"
    result.update(status=status, evidence=sorted(r["id"] for r in support),
                  sources=sorted(r["source"] for r in support))
    return result


def decide(history, query):
    return answer(prepare(history, query))

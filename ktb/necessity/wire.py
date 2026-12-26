"""Bind logical contrasts to a single scalar on the unchanged direct-reading wire."""

from copy import deepcopy

from ktb.channels import pack as compact
from ktb.direct.panel import LEGENDS, TASK, need, pack, render, visible
from ktb.direct.score import decode
from ktb.represent.formats import CODECS

from .build import replace


def aliases(history, width):
    need(width in ("original", "short"), "identifier width")
    result = {}
    for group, prefix in (("events", "e"), ("documents", "d")):
        for i, key in enumerate(sorted(row["key"] for row in history[group])):
            need(key not in result, "duplicate identifier")
            result[key] = key if width == "original" else prefix + str(i)
    return result


def rename(history, names):
    data = deepcopy(history)
    for row in data["events"] + data["documents"]:
        for attr in ("key", "replaces", "target"):
            if attr in row:
                row[attr] = names[row[attr]]
        if "sources" in row:
            row["sources"] = [names[d] for d in row["sources"]]
    return data


def coordinate(path, arm):
    if arm == "direct" or path[0] == "query":
        return path
    if path[1] == "documents":
        return ["history", 2, path[2], 1]
    columns = {
        "kind": [4], "value": [5], "effective": [6], "recorded": [7], "sources": [8, 0],
        "target": [9, "target"], "replaces": [9, "replaces"], "until": [9, "untilDay"],
    }
    return ["history", 3, path[2], *columns[path[3]]]


def erase(data, path):
    value = data
    for step in path:
        value = value[step]
    need(type(value) in (str, bool, int), "expected a single scalar")
    replace(data, path, None)


def mask(message, path):
    header, rest = message.encode("utf-8").split(b"\nHistory\n")
    payload, query = rest.split(b"\nQuery\n")
    body = dict(history=decode(payload), query=decode(query))

    def rebuild():
        return header + b"\nHistory\n" + compact(body["history"]) + b"\nQuery\n" + compact(body["query"])

    need(rebuild() == message.encode("utf-8"), "wire round trip")
    erase(body, path)
    return rebuild()


def project(messages, path):
    left, right = messages
    need(left != right, "missing contrast")
    a, b = [mask(m, path) for m in messages]
    need(a == b, "second wire difference or residual alias")
    return a.decode("utf-8")


def prompts(worlds, path, width, arm):
    original = deepcopy(worlds)
    for world in original:
        erase(world, path)
    need(pack(original[0]) == pack(original[1]), "second logical difference")
    names = aliases(worlds[0]["history"], width)
    mapping = visible(names, arm)
    need(len(set(mapping.values())) == len(names), "non-bijective labels")
    # Freeze both inputs before rendering. Preserve object order for the direct wire.
    expected_header = TASK + "\nFormat\n" + LEGENDS[arm]
    frozen = []
    for world in worlds:
        history = world["history"]
        need(names == aliases(history, width), "alias drift")
        data = rename(history, names)
        frozen.append((compact(data), pack(data), pack(world["query"]), CODECS[arm].encode(data)))

    messages = []
    for raw, expected_history, expected_query, expected_payload in frozen:
        message = render(decode(raw), decode(expected_query), arm)
        header, rest = message.split("\nHistory\n")
        payload, question = rest.split("\nQuery\n")
        # Inspect the actual dispatch text, including material outside the JSON.
        need(header == expected_header, "reader boundary header")
        need(question == expected_query, "reader boundary query")
        need(payload.encode() == expected_payload, "reader boundary history")
        need(pack(CODECS[arm].receive(payload)) == expected_history, "reader boundary history")
        messages.append(message)
    wire_path = coordinate(path, arm)
    masked = project(messages, wire_path)
    return mapping, wire_path, messages, masked

"""Closed input shapes and graph validation at the trusted boundary."""

import json
import re
from collections import defaultdict, deque

CHAIN = "depbridge/1.0.0"
GRAPH = "depgraph/1.0.0"
LIMIT = 4096
WORD = re.compile(r"[a-zA-Z0-9._-]{1,96}")
COMMON = {"kind", "id", "project", "source", "since", "seen"}
SPECIFIC = {
    "requires": {"parent", "child", "minimum"},
    "version": {"component", "version"},
    "waiver": {"rule", "accept", "until"},
    "revoke": {"waiver"},
}
NUMERIC = {"since", "seen", "minimum", "version", "accept", "until"}
QUERY = {"qid", "project", "root", "as_of", "known_at", "local"}


def require(ok):
    """Diagnostics deliberately contain no data from the request."""
    if not ok:
        raise ValueError("invalid compatibility input")


def line(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                       separators=(",", ":")) + "\n").encode()


def _unique(items):
    result = dict(items)
    require(len(items) == len(result))
    return result


def _integer(value):
    n = int(value)
    require(0 <= n < 2**53)
    return n


def _reject(_):
    raise ValueError("invalid number")


def loads(raw):
    """Parse UTF-8 before interpreting any payload or policy."""
    try:
        if type(raw) is bytes:
            raw = raw.decode("utf-8")
        require(type(raw) is str)
        value = json.loads(raw, object_pairs_hook=_unique, parse_int=_integer,
                           parse_constant=_reject, parse_float=_reject)
        line(value)  # Reject unpaired surrogates, including in keys.
        return value
    except (ValueError, RecursionError):
        raise ValueError("invalid compatibility JSON") from None


def _name(value):
    require(type(value) is str and WORD.fullmatch(value))


def _number(value):
    require(type(value) is int and 0 <= value < 2**53)


def _objects(rows):
    require(type(rows) is list and 1 <= len(rows) <= LIMIT)


def _fact(row):
    require(type(row) is dict)
    kind = row.get("kind")
    require(type(kind) is str and kind in SPECIFIC and row.keys() == COMMON | SPECIFIC[kind])
    for key, value in row.items():
        if key in NUMERIC:
            _number(value)
        elif key == "project" and kind == "requires":
            require(value == "*")
        else:
            _name(value)
    if kind == "waiver":
        require(row["since"] < row["until"])


def _topology(edges, portable):
    next_nodes = defaultdict(list)
    indegree = defaultdict(int)
    nodes = set()
    for parent, child in edges:
        next_nodes[parent].append(child)
        indegree[child] += 1
        nodes.update((parent, child))
    roots = nodes - indegree.keys()
    if portable:
        require(1 <= len(edges) <= 8 and len(roots) == 1)
        require(all(len(children) == 1 for children in next_nodes.values()))
    queue = deque(roots)
    count = 0
    while queue:
        node = queue.popleft()
        count += 1
        for child in next_nodes[node]:
            indegree[child] -= 1
            if indegree[child] == 0:
                queue.append(child)
    require(count == len(nodes) > 0)
    return nodes, roots if portable else nodes


def _check(facts, portable, root=None):
    if root is None:
        _objects(facts)
    else:
        _name(root)
        require(type(facts) is list and len(facts) <= LIMIT)
    index, sources, edges = {}, set(), set()
    for row in facts:
        _fact(row)
        require(row["id"] not in index and row["source"] not in sources)
        index[row["id"]] = row
        sources.add(row["source"])
        if row["kind"] == "requires":
            edge = row["parent"], row["child"]
            require(edge not in edges)
            edges.add(edge)
    if root is not None:
        require(len({r["project"] for r in facts if r["kind"] != "requires"}) <= 1)
        if edges:
            require({p for p, _ in edges} - {c for _, c in edges} == {root})
    if root is not None and not edges:
        nodes = roots = {root}
    else:
        nodes, roots = _topology(edges, portable)
    waivers, withdrawals = set(), set()
    for row in facts:
        kind = row["kind"]
        if kind == "version":
            require(row["component"] in nodes)
        elif kind == "waiver":
            key = row["project"], row["rule"]
            require(key not in waivers and index.get(row["rule"], {}).get("kind") == "requires")
            waivers.add(key)
        elif kind == "revoke":
            ref = row["waiver"]
            waiver = index.get(ref, {})
            require(waiver.get("kind") == "waiver" and waiver["project"] == row["project"])
            require(ref not in withdrawals)
            withdrawals.add(ref)
    return roots, sources


def validate(history):
    """Validate all partitions, including inactive and disconnected records."""
    require(type(history) is dict and history.keys() == {"protocol", "facts"})
    require(type(history["protocol"]) is str and history["protocol"] in (CHAIN, GRAPH))
    return _check(history["facts"], history["protocol"] == CHAIN)


def validate_packet(packet):
    """Check packet integrity. Only an authorized producer can ensure completeness."""
    require(type(packet) is dict)
    _name(packet.get("qid"))
    if "denied" in packet:
        require(packet.keys() == {"qid", "denied"} and packet["denied"] is True)
        return
    require(packet.keys() == {"qid", "root", "support"})
    _name(packet["root"])
    _check(packet["support"], False, packet["root"])


def validate_batch(history, queries):
    roots, sources = validate(history)
    _objects(queries)
    ids = set()
    for query in queries:
        require(type(query) is dict and query.keys() == QUERY)
        for key in ("qid", "root", "project"):
            _name(query[key])
        require(query["qid"] not in ids and query["root"] in roots)
        ids.add(query["qid"])
        _number(query["as_of"])
        _number(query["known_at"])
        policy = query["local"]
        require(type(policy) is dict and policy.keys() == {"reviewed", "hidden"})
        hidden = policy["hidden"]
        require(type(policy["reviewed"]) is bool and type(hidden) is list and len(hidden) <= LIMIT)
        for source in hidden:
            _name(source)
        require(len(set(hidden)) == len(hidden) and set(hidden) <= sources)

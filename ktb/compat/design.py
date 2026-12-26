"""Synthetic blocks. Labels and the experimental plan stay in the coordinator."""

from collections import defaultdict
from copy import deepcopy
from itertools import product
from random import Random

from .schema import CHAIN, line, require, validate, validate_batch

BASE_SEED = 7919
ARMS = ("full", "no_seen", "no_since", "final")
FAMILIES = ("familiar", "new")


def plan(seed, question_seed, blocks, window="early"):
    require(all(type(s) is int and 0 <= s < 2**256 for s in (seed, question_seed)))
    require(seed != BASE_SEED and seed != question_seed)
    require(type(blocks) is int and 1 <= blocks <= 64)
    require(window in ("early", "late"))
    return dict(design="compatibility/1", seed=seed, question_seed=question_seed,
                blocks=blocks, window=window)


def probes(seed, window):
    """Use the same relative probes in every block. Recheck after loss of access."""
    rng = Random(seed)
    start = {"early": 20, "late": 25}[window]
    day, known = (rng.randrange(start, start + 5) for _ in range(2))
    high = rng.choice([n for n in range(40, 50) if n != 45])
    return {
        "familiar": [(8, 8, "open"), (45, 45, "open"), (45, 45, "revoke"),
                     (45, 45, "open"), (50, 45, "open"), (45, 45, "unreviewed")],
        "new": [(high, known, "open"), (day, high, "open"), (day, known, "open"),
                (day, known, "revoke"), (day, known, "open"), (day, known, "requires")],
    }


def _block(stream, number, conditions):
    # Independent random streams keep labels fixed across treatment levels.
    labels = Random(stream.getrandbits(256))

    def name():
        return f"x{labels.getrandbits(80):020x}"

    length = 1 + number % 8
    nodes = [name() for _ in range(length + 1)]
    project, other = name(), name()
    versions = [stream.randint(0, 1000000) for _ in nodes]
    rows = []

    def add(kind, scope, **fields):
        row = dict(id=name(), source=name(), kind=kind, project=scope,
                   since=0, seen=0)
        row.update(fields)
        rows.append(row)
        return row

    for node, installed in zip(nodes, versions, strict=True):
        add("version", project, component=node, version=installed)
    add("version", other, component=nodes[-1], version=versions[-1] + 1)
    # An additional unmet rule can mask a change in evidence at the last edge.
    for j in range(1, length + 1):
        failing = j == length or (j == 1 and number % 3 == 2)
        minimum = versions[j] + 1 if failing else stream.randint(0, versions[j])
        rule = add("requires", "*", parent=nodes[j - 1], child=nodes[j], minimum=minimum)
    waiver = add("waiver", project, since=3, seen=4, until=50, rule=rule["id"], accept=versions[-1])
    revoke = add("revoke", project, waiver=waiver["id"])
    stream.shuffle(rows)
    sources = {"requires": rule["source"], "revoke": revoke["source"]}
    queries = {}
    for family, probes_ in conditions.items():
        queries[family] = [
            dict(qid=name(), project=project, root=nodes[0], as_of=a, known_at=k,
                 local=dict(reviewed=mode != "unreviewed", hidden=[sources[mode]] if mode in sources else []))
            for a, k, mode in probes_
        ]
    clocks = [(stream.randrange(10, 20), stream.randrange(30, 40)) for _ in range(2)]
    for variant, (seen, since, delta) in enumerate(product(*clocks, (0, 1))):
        revoke.update(seen=seen, since=since)
        waiver.update(accept=versions[-1] + delta)
        yield dict(block=number, variant=variant, history=dict(protocol=CHAIN, facts=deepcopy(rows)),
                   queries=deepcopy(queries))


def history_key(history):
    """Canonical linear topology, relative clocks and per-project multisets.

    Sources are one-to-one, so we can eliminate both ID alphabets after
    resolving all links. Original fact order still matters for W scoring.
    """
    roots, _ = validate(history)
    require(history["protocol"] == CHAIN)
    facts = history["facts"]
    start = min(min(r["since"], r["seen"]) for r in facts)
    by_id = {r["id"]: r for r in facts}
    edges = {r["parent"]: r for r in facts if r["kind"] == "requires"}
    order = [next(iter(roots))]
    while order[-1] in edges:
        order.append(edges[order[-1]]["child"])
    scopes = defaultdict(list)
    for r in facts:
        kind = r["kind"]
        if kind == "requires":
            shape = (order.index(r["child"]), r["minimum"])
        elif kind == "version":
            shape = (order.index(r["component"]), r["version"])
        else:
            waiver = r if kind == "waiver" else by_id[r["waiver"]]
            edge = by_id[waiver["rule"]]
            shape = (order.index(edge["child"]), waiver["accept"], waiver["until"] - start)
        scopes[r["project"]].append((kind, r["since"] - start, r["seen"] - start, *shape))
    return line([sorted(scopes.pop("*")), sorted(sorted(rows) for rows in scopes.values())])


def query_keys(history, questions):
    """Conservative overlap screen. Ignore names, IDs, hidden positions and project."""
    validate_batch(history, questions)
    roles = {r["source"]: r["kind"] for r in history["facts"]}
    start = min(min(r["since"], r["seen"]) for r in history["facts"])
    return {
        (q["as_of"] - epoch, q["known_at"] - epoch, q["local"]["reviewed"],
         tuple(sorted(roles[s] for s in q["local"]["hidden"])))
        for q in questions for epoch in (0, start)
    }


def dataset(config):
    """Materialize and screen every input before any result is computed."""
    require(type(config) is dict and set(config) == {"design", "seed", "question_seed", "blocks", "window"})
    require(line(config) == line(plan(config["seed"], config["question_seed"],
                                      config["blocks"], config["window"])))
    conditions = probes(config["question_seed"], config["window"])
    cases, keys = [], set()
    for cohort, seed, size in (("base", BASE_SEED, 8), ("generated", config["seed"], config["blocks"])):
        source = Random(seed)
        for group in range(size):
            stream = Random(source.getrandbits(256))
            for case in _block(stream, group, conditions):
                h, qs = case["history"], case["queries"]
                key = history_key(h)
                require(key not in keys)
                keys.add(key)
                validate_batch(h, qs["familiar"] + qs["new"])
                require(query_keys(h, qs["familiar"]).isdisjoint(query_keys(h, qs["new"])))
                cases.append(dict(cohort=cohort, **case))
    return cases

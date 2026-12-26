"""Construct labelled contrasts before rendering or evaluating a message."""

import json
import random
import uuid
from collections import Counter
from copy import deepcopy
from datetime import date, timedelta

from ktb.direct.panel import need, pack, sha

AXES = (
    "subject", "attribute", "as_of", "known_at", "qualifiers", "until", "replaces", "target",
    "rank_effective", "rank_recorded", "rule_value", "kind", "operation", "check_value",
    "source", "unrelated_text",
)


def replace(obj, path, value):
    for step in path[:-1]:
        obj = obj[step]
    obj[path[-1]] = value


def pair(axis, world, path, change, expected):
    other = deepcopy(world)
    replace(other, path, change)
    kind = {"source": "evidence", "unrelated_text": "invariant"}.get(axis, "action")
    case = dict(axis=axis, kind=kind, path=path, worlds=[world, other], expected=expected)
    return dict(case, digest=sha(pack(case)))


def construct(seed, axis, variant):
    """Use local roles to designate evidence explicitly, without resolving any history."""
    rng = random.Random(f"008/{seed}/{axis}/{variant}")
    epoch = date(2020, 1, 1) + timedelta(days=rng.randrange(2400))
    cut = rng.randrange(18, 60)
    midpoint = rng.randrange(7, cut - 5)
    keys, docs, rows = {}, {}, {}

    def day(n):
        return (epoch + timedelta(days=n)).isoformat()

    def opaque():
        return str(uuid.UUID(int=rng.getrandbits(128), version=4))

    def document(role):
        if role not in docs:
            docs[role] = dict(key=opaque(), text=f"Archive entry {rng.getrandbits(40):010x}")
        return docs[role]["key"]

    site = f"Site {rng.randrange(100)}"
    gate = f"Gate {rng.randrange(100)}"
    scope = dict(environment="blue")
    if variant:
        scope["zone"] = "east"
    query = dict(op="handover", subject=site, attribute=gate, qualifiers=dict(scope),
                 as_of=day(cut), known_at=day(cut))

    def add(role, kind, value, start=1, recorded=None, **extra):
        keys[role] = opaque()
        rows[role] = dict(
            key=keys[role], actor=rng.choice(("unit", "inspector", "desk")),
            subject=site, attribute=gate, qualifiers={} if kind == "choice" else scope,
            kind=kind, value=value, effective=day(start),
            recorded=day(start if recorded is None else recorded), sources=[document(role)],
        )
        rows[role].update(extra)

    def gold(action, *roles, links=None):
        return dict(status="known", value=action, events=sorted(keys[r] for r in roles),
                    sources=sorted(document(r) for r in (roles if links is None else links)))

    # These two rows always precede the variable kind. The first fixes dayZero.
    add("anchor", "option", False, 0)
    add("remote", "rule", True, subject="Outpost")
    for n in range(rng.randint(1, 3) + variant):
        start = rng.randint(1, cut - 1)
        if rng.randrange(2):
            add(f"noise{n}", "rule", bool(rng.randrange(2)), start, cut + rng.randint(1, 9))
        else:
            add(f"noise{n}", "fact", "queued", start, attribute="Counter")

    p = not variant
    yes, no = ("issue", "deny") if p else ("deny", "issue")
    passed, failed = ("close", "check") if p else ("check", "close")
    path = ["query", axis]
    if axis in ("subject", "attribute", "qualifiers"):
        change = {"subject": "Annex", "attribute": "Bridge", "qualifiers": "red"}[axis]
        override = change
        if axis == "qualifiers":
            path.append("environment")
            override = dict(scope, environment=change)
        add("R", "rule", p)
        add("S", "rule", not p, **{axis: override})
        first = ["R"]
        if variant:
            add("T", "rule", p, midpoint)
            first.append("T")
        expected = [gold(yes, *first), gold(no, "S")]
    elif axis == "as_of":
        add("R", "rule", p)
        add("S", "rule", not p, midpoint, replaces=keys["R"])
        if variant:
            add("T", "rule", p, 2, until=day(midpoint))
        query[axis], change = day(midpoint - 1), day(midpoint)
        expected = [gold(yes, *(["R", "T"] if variant else ["R"])), gold(no, "S")]
    elif axis == "replaces":
        add("R", "rule", p)
        add("S", "rule", not p, 2)
        add("X", "rule", p, midpoint, replaces=keys["R"], until=day(cut - variant))
        path, change = ["X", "replaces"], keys["S"]
        expected = [gold(no, "S"), gold(yes, "R")]
    elif axis in ("kind", "rule_value", "source", "unrelated_text"):
        add("R", "rule", p, midpoint)
        if variant:
            add("P", "rule", not p, 2)
            rows["R"]["replaces"] = keys["P"]
        if axis == "kind":
            add("S", "option", not p, 3)
            path, change = ["S", "kind"], "rule"
            expected = [gold(yes, "R"), gold("check", "R", "S")]
        elif axis == "rule_value":
            path, change = ["R", "value"], not p
            expected = [gold(yes, "R"), gold(no, "R")]
        elif axis == "source":
            path, change = ["R", "sources", 0], document("other")
            expected = [gold(yes, "R"), gold(yes, "R", links=["other"])]
        else:
            document("other")
            path, change = ["documents", "other", "text"], "Archived copy"
            expected = [gold(yes, "R"), gold(yes, "R")]
    else:
        query["op"] = "release"
        if variant:
            add("P", "choice", "prior")
        add("D", "choice", "first", 2, **({"replaces": keys["P"]} if variant else {}))
        if axis in ("known_at", "target"):
            add("E", "choice", "second", 3, midpoint, replaces=keys["D"])
            add("C", "check", not p, 4, target=keys["D" if axis == "known_at" else "E"])
            add("F", "check", p, 5, midpoint, target=keys["E"])
            if axis == "known_at":
                query[axis], change = day(midpoint - 1), day(midpoint)
                expected = [gold(failed, "D", "C"), gold(passed, "E", "F")]
            else:
                path, change = ["F", "target"], keys["D"]
                expected = [gold(passed, "E", "F"), gold(failed, "E", "C")]
        elif axis in ("until", "rank_effective", "rank_recorded"):
            add("C", "check", not p, midpoint, midpoint + 3, target=keys["D"])
            if axis == "until":
                add("F", "check", p, midpoint + 1, target=keys["D"], until=day(cut))
                path, change = ["F", "until"], day(cut + 1)
            elif axis == "rank_effective":
                add("F", "check", p, midpoint - 1, midpoint + 2, target=keys["D"])
                path, change = ["F", "effective"], day(midpoint + 1)
            else:
                add("F", "check", p, midpoint, midpoint + 2, target=keys["D"])
                path, change = ["F", "recorded"], day(midpoint + 4)
            expected = [gold(failed, "D", "C"), gold(passed, "D", "F")]
        elif axis == "operation":
            add("C", "check", p, midpoint, target=keys["D"])
            add("R", "rule", not p)
            path, change = ["query", "op"], "handover"
            expected = [gold(passed, "D", "C"), gold(no, "R")]
        else:
            need(axis == "check_value", "unknown family")
            add("C", "check", p, midpoint, target=keys["D"])
            path, change = ["C", "value"], not p
            expected = [gold(passed, "D", "C"), gold(failed, "D", "C")]

    order = list(rows)[2:]
    rng.shuffle(order)
    prefix = ["anchor", "remote"]
    rng.shuffle(prefix)
    order = prefix + order
    papers = list(docs)
    rng.shuffle(papers)
    history = dict(events=[rows[r] for r in order], documents=[docs[r] for r in papers])
    if path[0] == "documents":
        path = ["history", "documents", papers.index(path[1]), "text"]
    elif path[0] != "query":
        path = ["history", "events", order.index(path[0]), *path[1:]]
    # The direct encoder respects object insertion order. Use the same order as panel.json.
    world = json.loads(pack(dict(history=history, query=query)))
    return pair(axis, world, path, change, expected)


def structure(world):
    """Forget opaque keys, order, absolute dates, names and prose. Keep relative clocks."""
    q = world["query"]
    origin = date.fromisoformat(q["as_of"])

    def offset(day):
        return (date.fromisoformat(day) - origin).days

    events = world["history"]["events"]

    def shape(e):
        return [
            e["kind"], e["value"], e["subject"] == q["subject"], e["attribute"] == q["attribute"],
            e["qualifiers"] == q["qualifiers"], offset(e["effective"]), offset(e["recorded"]),
            offset(e["until"]) if "until" in e else None, len(e["sources"]),
        ]

    labels = {e["key"]: shape(e) for e in events}
    linked = [pack([shape(e), labels.get(e.get("target")), labels.get(e.get("replaces"))])
              for e in events]
    return pack([q["op"], offset(q["known_at"]), sorted(linked)])


def diversity(cases, panels=1):
    need(Counter(c["axis"] for c in cases) == dict.fromkeys(AXES, panels * 2), "family inventory")
    shapes = {tuple(sorted(map(structure, c["worlds"]))) for c in cases}
    need(len(shapes) == len(cases), "duplicate structure")
    sides = {sha(pack(w)) for c in cases for w in c["worlds"]}
    need(len(sides) == 2 * len(cases), "duplicate side")


def generate(seed):
    cases = [construct(seed, axis, variant) for axis in AXES for variant in (0, 1)]
    diversity(cases)
    return cases

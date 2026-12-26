"""Synthetic query contrasts. Labels and evidence are constructed before import."""

from datetime import date, timedelta
from itertools import product

from .model import ACTIONS, unique

AXES = ("as_of", "known_at", "subject", "attribute")
OUTCOMES = tuple(product((True, False), repeat=2))
GROUPS = ("familiar", "held_out")


def signature(public, op):
    """Classify edges independently of names, absolute time and serialization."""
    rows = unique(public["events"])
    features = set()
    for e in rows.values():
        old = rows.get(e.get("replaces"))
        if not old or any(e[k] != old[k] for k in ("kind", "subject", "attribute", "qualifiers")):
            continue
        if e["kind"] == "rule" and e["qualifiers"]:
            chain = "replaces" in old
            delayed = e["recorded"] > e["effective"]
            features.add(("chain" if chain else "single") + ("-late" if delayed else "-instant"))
        if e["kind"] == "choice" and not e["qualifiers"]:
            stale = any(
                c["kind"] == "check"
                and c.get("target") == old["key"]
                and c["value"] is True
                and c["qualifiers"]
                and all(c[k] == old[k] for k in ("subject", "attribute"))
                for c in rows.values()
            )
            features.add("superseded-target" if stale else "replaced-choice")
    reserved = {"handover": "chain-late", "release": "superseded-target"}
    return sorted(features), GROUPS[int(reserved[op] in features)]


def world(q, value, *events):
    return {
        "query": q,
        "events": sorted(e["key"] for e in events),
        "expected": {
            "status": "known",
            "value": value,
            "sources": sorted(e["sources"][0] for e in events),
        },
    }


def build(rng, axis, op, group, outcomes, variant):
    """One history per call. Independent of reader code and SDK IDs."""
    base = date(2024, 1, 1) + timedelta(days=rng.randrange(900))

    def day(n):
        return (base + timedelta(days=n)).isoformat()

    def token():
        return "%024x" % rng.getrandbits(96)

    rows, docs = [], []
    held = group == "held_out"
    scope = {"recipient": "Team " + token()[:6]} if op == "handover" else {"environment": "blue"}
    remote = {"recipient": "Team " + token()[:6]} if op == "handover" else {"environment": "green"}
    subject, attribute = "Depot " + token()[:6], "Gate " + token()[:6]
    time_axis = axis in AXES[:2]
    transition = rng.randrange(18, 30)
    # A two-edge immediate chain and a single delayed edge occur in development.
    chain = held or variant % 2 == 0
    delay = rng.randrange(2, 7) if held or not chain or op == "release" else 0
    registered = transition + delay
    q = {
        "op": op,
        "subject": subject,
        "attribute": attribute,
        "qualifiers": scope,
        "as_of": day(transition + rng.randrange(1, 6)),
        "known_at": day(registered + rng.randrange(1, 7)),
    }
    left, right = q.copy(), q.copy()
    if time_axis:
        pivot = transition if axis == "as_of" else registered
        left[axis], right[axis] = day(pivot - rng.randrange(1, 5)), day(pivot)
    else:
        right[axis] = ("Depot " if axis == "subject" else "Gate ") + token()[:6]

    def add(at, kind, value, start, known, scope, *, previous=None, target=None, end=None):
        doc = token()
        docs.append(
            {"key": doc, "text": "Operations register entry " + token()[: rng.randrange(8, 21)] + "."}
        )
        row = {
            "key": token(),
            "sources": [doc],
            "actor": {"check": "probe", "choice": "owner", "rule": "manager"}[kind],
            "kind": kind,
            "value": value,
            "subject": at["subject"],
            "attribute": at["attribute"],
            "qualifiers": scope,
            "effective": day(start),
            "recorded": day(known),
        }
        if previous:
            row["replaces"] = previous["key"]
        if target:
            row["target"] = target["key"]
        if end:
            row["until"] = day(end)
        rows.append(row)
        return row

    def choice_for(at):
        old = add(at, "choice", token(), 1, 1, {})
        if held or variant % 2 == 0:
            if held:
                add(at, "check", True, 2, 3, scope, target=old)
                # A stale success would outrank the applicable check if its target changed.
                stale = 10 if time_axis else transition + 1
                add(at, "check", True, stale, stale if time_axis else registered + 1, scope, target=old)
            return add(at, "choice", token(), 4, 5, {}, previous=old)
        add(at, "check", True, 2, 3, scope, target=old)
        return old

    def rule_before(at):
        root = add(at, "rule", bool(rng.getrandbits(1)), 1, 1, scope) if chain else None
        return add(at, "rule", bool(rng.getrandbits(1)), 6, 6, scope, previous=root)

    worlds = []
    current = choice = None
    for i, (at, positive) in enumerate(zip((left, right), outcomes, strict=True)):
        start, known = transition, registered
        if time_axis and not i:
            start, known = 7, 8
        if op == "handover":
            if not time_axis or not i:
                # The earlier time query needs the penultimate rule itself.
                if time_axis:
                    current = add(at, "rule", bool(rng.getrandbits(1)), 1, 1, scope) if chain else None
                else:
                    current = rule_before(at)
            if time_axis and not i and not delay:
                known = start
            current = add(at, "rule", positive, start, known, scope, previous=current)
            proof = [current]
        else:
            if not time_axis or not i:
                choice = choice_for(at)
                current = None
            current = add(at, "check", positive, start, known, scope, previous=current, target=choice)
            proof = [choice, current]
        action = ACTIONS[op]
        worlds.append(world(at, action.positive if positive else action.negative, *proof))
        # Irrelevant records can be early, tied or more recent than a real decision.
        for _ in range(rng.randrange(0, 5)):
            add(
                at,
                current["kind"],
                bool(rng.getrandbits(1)),
                rng.randrange(1, transition + 3),
                rng.randrange(1, registered + 2),
                remote,
                target=choice,
            )
        # An expiry can be recorded retroactively. A later notice cannot revive it.
        end = (date.fromisoformat(left["as_of"]) - base).days
        notice = (date.fromisoformat(at["known_at"]) - base).days
        for j in range(rng.randrange(1, 4)):
            add(
                at,
                current["kind"],
                bool(rng.getrandbits(1)),
                end - 1 - j,
                rng.choice([3, notice, rng.randrange(1, notice + 1)]),
                scope,
                target=choice,
                end=end - j,
            )
    for _ in range(rng.randrange(5)):
        add(dict(q, subject="Depot " + token()[:6]), "rule", bool(rng.getrandbits(1)), 1, 2, scope)
    # Include longer histories without a corresponding outcome preference.
    if variant % 2:
        for _ in range(rng.randrange(5, 14)):
            at = dict(rng.choice((left, right)), attribute="Gate " + token()[:6])
            add(at, "rule", bool(rng.getrandbits(1)), rng.randrange(1, 29), rng.randrange(1, 31), scope)
    rng.shuffle(rows)
    rng.shuffle(docs)
    return {
        "axis": axis,
        "public": {"events": rows, "documents": docs},
        "worlds": worlds,
        "group": "stable" if outcomes[0] == outcomes[1] else "switch",
    }


def unchanged(cases):
    """A date inside one validity window or two irrelevant entity lookups."""
    for axis in AXES:
        case = next(c for c in cases if c["axis"] == axis)
        a = case["worlds"][0]
        if axis in AXES[:2]:
            b = dict(a, query=dict(a["query"], **{axis: "2026-03-07"}))
        else:
            a, b = [world(dict(a["query"], **{axis: label}), "check") for label in ("South", "North")]
        yield {"axis": axis, "group": "unchanged", "public": case["public"], "worlds": [a, b]}

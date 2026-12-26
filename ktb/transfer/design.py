"""Synthetic blocks. Never pass a case or question row to a reader."""

from copy import deepcopy
from itertools import product
from random import Random
from uuid import UUID

from ktb.model import canonical
from ktb.necessity.wire import rename
from ktb.sufficiency.design import generate


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def rng(seed):
    require(type(seed) is int and 0 <= seed < 2**256, "seed outside unsigned 256-bit range")
    return Random(seed)


def stamp(day):
    return f"2025-03-{day:02d}"


def base():
    histories, _ = generate()
    return [
        {"id": f"base-{i}", "group": "base", "history": item["history"]}
        for i, item in enumerate(histories)
    ]


def cases(seed, groups):
    """Eight within-block contrasts. Hold IDs and documents fixed within each block."""
    source = rng(seed)
    require(type(groups) is int and 1 <= groups <= 64, "groups must be in 1..64")
    result = []
    offset = source.randrange(3)
    for block in range(groups):
        count = 2 + (offset + block) % 3
        # A separate stream prevents label generation from determining the treatments.
        labels = Random(source.getrandbits(256))

        def key(stream=labels):
            return str(UUID(int=stream.getrandbits(128), version=4))

        docs = [{"key": key(), "text": f"Log {i}"} for i in range(count + 3)]
        sources = source.sample(docs, count + 2)
        events = []
        for i in range(count + 2):
            event = dict(
                key=key(), actor="station", subject="Depot", attribute="Gate",
                sources=[sources[i]["key"]],
            )
            if i < count:
                event.update(
                    kind="choice", qualifiers={}, effective=stamp(i + 1), recorded=stamp(i + 1),
                    value=f"route-{source.getrandbits(64):016x}",
                )
                if i:
                    event["replaces"] = events[-1]["key"]
                    if i == count - 1 and block % 4:
                        event["value"] = (False, 0, "")[block % 4 - 1]
            else:
                early = i == count
                # Guarantee at least one pair with a decisive earlier check.
                target = count - 1 if block % 3 == 0 else source.randrange(count)
                event.update(
                    kind="check", qualifiers={"environment": "blue"},
                    target=events[target]["key"],
                    effective=stamp(source.choice((5, 6, 7) if early else (8, 9, 10))),
                    recorded=stamp(source.choice((7, 8, 9))),
                )
            events.append(event)
        # A late block contrasts both dates collapsed by cut10. Include an
        # early block first so a new effective cutoff always has a witness.
        days = source.choice(((9, 11), (11, 12))) if block else (9, 11)
        events[-1]["value"] = source.choice((False, True))
        for j, (day, first, target) in enumerate(product(days, (False, True), (count - 2, count - 1))):
            events[0]["recorded"] = stamp(day)
            events[-2]["value"] = first
            events[-1]["target"] = events[target]["key"]
            result.append({
                "id": f"block-{block}-{j}", "group": f"block-{block}",
                "history": deepcopy({"events": events, "documents": docs}),
            })
    return result


def semantic_key(history):
    """Erase arbitrary event and document names by order of occurrence."""
    names = {
        row["key"]: prefix + str(i)
        for group, prefix in (("events", "e"), ("documents", "d"))
        for i, row in enumerate(history[group])
    }
    return canonical(rename(history, names))


def question(as_of, known_at, access="open"):
    return {
        "qid": f"{as_of:02d}@{known_at:02d}/{access}",
        "query": {
            "subject": "Depot", "attribute": "Gate", "op": "release",
            "qualifiers": {"environment": "blue"},
            "as_of": stamp(as_of), "known_at": stamp(known_at),
        },
        "reviewed": access != "unreviewed",
        "hidden": [] if access in ("open", "unreviewed") else access.split("+"),
    }


def familiar():
    return [question(10, day) for day in (9, 10, 11)]


def grid():
    return [
        question(*axes)
        for axes in product((7, 8, 10), (9, 10, 11), ("open", "D2", "O1", "O2", "unreviewed"))
    ]


def questions(seed):
    """Later registration windows and independent mixed-policy probes outside the grid."""
    source = rng(seed)
    return [
        question(7, source.randint(13, 31)),
        question(source.randint(7, 9), source.randint(7, 8)),
        question(source.randint(5, 9), source.randint(6, 8), "O1"),
        question(source.randint(11, 31), source.randint(13, 31), "O2"),
        question(source.randint(5, 6), source.randint(9, 31)),
        question(source.randint(8, 10), source.randint(12, 31), "D1"),
        question(source.randint(7, 10), source.randint(12, 31), "O1+O2"),
        question(source.randint(11, 31), source.randint(12, 31), "unreviewed"),
    ]


def policy(history, row):
    """Bind roles once on the generated source, before any permutation, projection or renaming."""
    roles = {}
    for kind, prefix in (("choice", "D"), ("check", "O")):
        selected = (e for e in history["events"] if e["kind"] == kind)
        roles.update({prefix + str(i): e["key"] for i, e in enumerate(selected, 1)})
    return {"reviewed": row["reviewed"], "hidden": [roles[k] for k in row["hidden"]]}

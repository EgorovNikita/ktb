"""Paired nuisance checks with fixed queries, keys and required evidence."""

from collections import Counter
from copy import deepcopy

from . import admission
from .physical import require


def variant(pair, mode, rng):
    case = deepcopy(pair.case)
    public = case["public"]
    rows = public["events"]
    left, right = [w["query"] for w in case["worlds"]]
    if mode == "expired_notice":
        row = next(e for e in rows if e.get("until", "9999") <= min(left["as_of"], right["as_of"]))
        last = max(left["known_at"], right["known_at"])
        row["recorded"] = last if row["recorded"] != last else min(e["effective"] for e in rows)
    elif mode == "other_scope":
        role = "rule" if left["op"] == "handover" else "check"
        r = next(
            e
            for e in rows
            if e["kind"] == role
            and e["subject"] == left["subject"]
            and e["attribute"] == left["attribute"]
            and e["qualifiers"] == left["qualifiers"]
        )
        for _ in range(rng.randint(1, 4)):
            key, doc, scope = ("%024x" % rng.getrandbits(96) for _ in range(3))
            field = next(iter(left["qualifiers"]))
            extra = {
                "key": key,
                "sources": [doc],
                "actor": r["actor"],
                "kind": role,
                "value": bool(rng.getrandbits(1)),
                "subject": r["subject"],
                "attribute": r["attribute"],
                "qualifiers": {field: scope},
                "effective": left["as_of"],
                "recorded": left["known_at"],
            }
            if role == "check":
                extra["target"] = r["target"]
            rows.append(extra)
            public["documents"].append(
                {"key": doc, "text": "Register entry %024x." % rng.getrandbits(96)}
            )
        rng.shuffle(rows)
        rng.shuffle(public["documents"])
    else:
        raise ValueError("unknown invariance mode")
    altered = admission.admit(case, pair.split)
    require(pair.packet != altered.packet and pair.proofs == altered.proofs, "nuisance changed truth")
    require(case["worlds"] == pair.case["worlds"], "nuisance changed queries")
    return altered


def series(pairs, rng):
    # One per axis, operation, status and split. Equal sample counts in both modes.
    cells = {}
    counts = Counter()
    for pair in pairs:
        k = (pair.case["axis"], pair.case["worlds"][0]["query"]["op"], pair.case["group"], pair.split)
        counts[k] += 1
        cells.setdefault(k, []).append(pair)
    require(len(cells) in (16, 32) and len(set(counts.values())) == 1, "nuisance coverage")
    selected = [p for cell in cells.values() for p in cell[: 32 // len(cells)]]
    require(len(selected) == 32, "nuisance shortfall")
    output = {"matched_reference": selected}
    for mode in ("expired_notice", "other_scope"):
        output[mode] = [variant(p, mode, rng) for p in selected]
    return output

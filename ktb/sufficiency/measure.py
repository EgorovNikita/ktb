"""Partition by actual bytes. Compare whole typed vectors under a uniform prior."""

from collections import Counter, defaultdict
from itertools import product

from ktb.direct.panel import need, pack
from ktb.represent.measure import chunk

from .design import FAMILIES, PROFILES
from .judge import projected


def partition(values):
    groups = defaultdict(list)
    for i, value in enumerate(values):
        groups[value].append(i)
    need(groups, "empty sample")
    return list(groups.values())


def targets(data, family, profile):
    if profile == "history":
        return (pack(data["history"]),)
    return tuple(
        pack(data["truth"][day] if profile == "both" else data["truth"][day][profile])
        for day in family.split("+")
    )


def vectors(dataset):
    return {
        (family, profile): [targets(case, family, profile) for case in dataset]
        for family, profile in product(FAMILIES, PROFILES)
    }


def analyze(mode, groups, gold, predictions):
    matrix, counts = [], []
    for (family, profile), truth in gold.items():
        guess = predictions[family, profile]
        sizes = []
        witness = None
        for group in groups:
            votes = Counter(truth[i] for i in group)
            sizes.append(sorted(votes.values(), reverse=True))
            if len(votes) > 1 and witness is None:
                left = group[0]
                right = next(i for i in group if truth[i] != truth[left])
                if profile == "history":
                    day, field = None, "events[0].recorded"
                else:
                    day = next(
                        d for j, d in enumerate(family.split("+")) if truth[left][j] != truth[right][j]
                    )
                    field = None
                witness = {"left": left, "right": right, "day": day, "field": field}
            need(len({guess[i] for i in group}) == 1, "decoded with a side channel")
        bad = sum(len(v) > 1 for v in sizes)
        best = sum(v[0] for v in sizes)
        exact = sum(a == b for a, b in zip(truth, guess, strict=True))
        need(exact <= best and (bad or exact == len(truth)), "vector guarantee")
        key = {"projection": mode, "family": family, "profile": profile}
        matrix.append(
            dict(
                **key,
                classes=len(groups),
                bad=bad,
                best=best,
                n=len(truth),
                sufficient=bad == 0,
                exact=exact,
                witness=witness,
            )
        )
        counts.append(dict(**key, target_multiplicities=sizes))
    return matrix, counts


def canonical(cases, mode):
    return partition(pack(projected(case["history"], mode)) for case in cases)


def costs(transfers, requests, matrix):
    """Count complete transmitted strings, then charge each occurrence."""
    texts = list(
        dict.fromkeys(
            [s for batch in transfers.values() for s in batch]
            + [s for q in requests.values() for s in q.values()]
        )
    )
    lengths = {"bytes": [len(s.encode()) for s in texts], **chunk(texts)}
    result, ledger = [], {}
    for unit, sizes in lengths.items():
        lookup = dict(zip(texts, sizes, strict=True))
        sent = {mode: [lookup[t] for t in batch] for mode, batch in transfers.items()}
        asked = {d: {k: lookup[s] for k, s in q.items()} for d, q in requests.items()}
        ledger[unit] = {"transfers": sent, "requests": asked}
        for row in matrix:
            if not row["sufficient"]:
                continue
            mode, family, profile = (row[k] for k in ("projection", "family", "profile"))
            tasks = {"history": (), "both": ("release", "memory")}.get(profile, (profile,))
            first = sum(sent[mode])
            later = row["n"] * sum(asked[d][k] for d in family.split("+") for k in tasks)
            result.append(
                {
                    "projection": mode,
                    "family": family,
                    "profile": profile,
                    "unit": unit,
                    "transfer": first,
                    "queries": later,
                    "total": first + later,
                    "exact": row["exact"],
                    "per_thousand": 1000 * row["exact"] / (first + later),
                }
            )
    return result, ledger

"""Typed KTB-005/2 cells and necessary conditions on aggregated observations."""

from collections import defaultdict
from functools import cache
from itertools import product

METRICS = set(
    """pairs queries collisions rejected_swaps exact supported false_grants
ungrounded_grants justified_grants retained_grants abstentions exact_pairs
supported_pairs distinct_calls""".split()
)
ADDITIVE = METRICS - {"distinct_calls"}
NOISE = ("matched_reference", "expired_notice", "other_scope")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def count(n):
    return type(n) is int and n >= 0


def cells(plan, series, public):
    """Return each typed leaf's (pairs, justified grants or None)."""
    axes = plan["axes"]
    ops = plan["operations"]
    splits = ["familiar"] if public else ["familiar", "held_out"]
    kinds = ["switch", "stable"]
    if series == "fields":
        for axis, (op, *_) in plan["field_axes"].items():
            only = axis in ("role", "absence")
            for kind in kinds[:1] if only else kinds:
                yield (axis, op, "contrast", kind), (8 if only else 4, 4)
    elif series == "unchanged":
        for i, axis in enumerate(axes):
            yield (axis, "handover", "familiar", "unchanged"), (1, 2 if i < 2 else 0)
    elif series == "calibration":
        yield from ((key, (2, 2)) for key in product(axes, ["handover"], splits, kinds))
    else:
        n = (2 if series in NOISE else 8) // len(splits)
        for key in product(axes, ops, splits, kinds):
            yield key, (n, None if series in NOISE and key[-1] == "stable" else n)


def memberships(leaves):
    groups = defaultdict(set)
    for leaf in leaves:
        a, o, s, k = leaf
        for parts in [("all",), (a,), (o,), (s,), (k,), (a, s), (a, s, k), (s, k), leaf]:
            groups["/".join(parts)].add(leaf)
    return dict(groups)


def row_bounds(row, where, incompatible=True, switch=False, stable=False):
    def check(ok, why):
        require(ok, f"{where}: {why}")

    check(set(row) == METRICS and all(map(count, row.values())), "counter schema or type")
    n, q, e, s, j, r, f, u, a, c, d, ep, sp = (
        row[k]
        for k in (
            "pairs",
            "queries",
            "exact",
            "supported",
            "justified_grants",
            "retained_grants",
            "false_grants",
            "ungrounded_grants",
            "abstentions",
            "collisions",
            "distinct_calls",
            "exact_pairs",
            "supported_pairs",
        )
    )
    check(
        n > 0 and q == 2 * n and row["rejected_swaps"] == (q if incompatible else 0),
        "denominator or swaps",
    )
    check(s <= e <= q and j <= q, "success or justification total")
    check(max(0, s + j - q) <= r <= min(s, j), "retained grants incompatible with support")
    check(
        f <= min(u, q - j) and u - f <= min(e - s, j - r) and r + u <= q and e + f + a <= q,
        "grant or abstention overlap",
    )
    for x, both, key in ((e, ep, "exact"), (s, sp, "supported")):
        check(max(0, x - n) <= both <= x // 2, f"impossible {key} pairs")
    check(0 <= ep - sp <= e - s, "pair support loss")
    check(c <= n and 1 + (c < n) <= d <= q - c, "distinct inputs or collisions")
    if stable or not incompatible:
        check(e - 2 * ep <= n - c, "stable collision with one exact side")
    if not incompatible:
        check(s - 2 * sp <= n - c, "unchanged collision with one supported side")
    if incompatible:
        check(sp <= n - c and s <= q - c, "incompatible trace collision")
    if switch:
        check(ep <= n - c and e <= q - c, "switched decision collision")


def subset(a, b, where):
    small, large = a["distinct_calls"], b["distinct_calls"]

    def check_loss(row):
        return row["queries"] - row["collisions"] - row["distinct_calls"]

    require(small <= large, where + ": subset has more distinct inputs")
    require(check_loss(a) <= check_loss(b), where + ": subset loses more distinct inputs")


def unions(groups, members, where):
    # A missing dispatch after within-pair deduplication remains missing in every superset.
    # Cache the cheapest disjoint cover. Picking the first uncovered leaf prevents permutations.
    index = {x: 1 << i for i, x in enumerate(sorted(members["all"]))}
    masks = {k: sum(index[x] for x in v) for k, v in members.items()}
    cost = {}
    for k, m in masks.items():
        for h, t in masks.items():
            if m & t == m:
                subset(groups[k], groups[h], f"{where}/{k} in {h}")
        cost[m] = groups[k]["distinct_calls"]
    # A part with no local duplicates cannot improve on single-leaf costs.
    useful = [
        m
        for m, d in cost.items()
        if m.bit_count() == 1 or d < sum(cost[b] for b in index.values() if m & b)
    ]

    @cache
    def cheapest(mask):
        if not mask:
            return 0
        bit = mask & -mask
        return min(cost[m] + cheapest(mask ^ m) for m in useful if bit & m and m & mask == m)

    for name, m in masks.items():
        require(cost[m] <= cheapest(m), f"{where}/{name}: distinct inputs exceed disjoint partition")


def check_series(plan, series, policies, public):
    leaves = dict(cells(plan, series, public))
    members = memberships(leaves)
    require(set(policies) == set(plan["policies"]), series + ": policies")
    for policy, groups in policies.items():
        loc = f"{series}/{policy}"
        require(groups.keys() == members.keys(), loc + ": group inventory")
        for key, group in members.items():
            row = groups[key]
            where = loc + "/" + key
            require(set(row) == METRICS and all(map(count, row.values())), where + ": invalid counters")
            parts = [groups["/".join(item)] for item in group]
            for metric in ADDITIVE:
                require(
                    row[metric] == sum(part[metric] for part in parts), where + ": total drift " + metric
                )
            row_bounds(
                row,
                where,
                series != "unchanged",
                switch=all(x[-1] == "switch" for x in group),
                stable=all(x[-1] == "stable" for x in group),
            )
            require(
                row["justified_grants"] == policies["stock"][key]["justified_grants"],
                where + ": policy truth",
            )
            if policy in ("stock", "safe"):
                require(
                    row["supported"] == row["queries"] and row["collisions"] == 0,
                    where + ": full recovery",
                )
        for leaf, (n, grants) in leaves.items():
            tag = "/".join(leaf)
            row = groups[tag]
            where = loc + "/" + tag
            axis, op, _, kind = leaf
            j = row["justified_grants"]
            require(
                row["pairs"] == n and (j == grants if grants is not None else j % 2 == 0),
                where + ": cell balance",
            )
            masked = (
                policy == "constant"
                or (
                    policy == "sparse"
                    and (series != "fields" or axis in ("priority", "registration", "expiry"))
                )
                or (
                    policy in ("native_rank", "latest_scoped")
                    and (
                        axis in ("target", "expiry", "predecessor", "role")
                        or (policy == "native_rank" and axis in ("scope", "absence"))
                    )
                )
            )
            require(row["collisions"] == n * masked, where + ": projection collision")
            if policy == "constant":
                exact = (
                    2 * n - j
                    if op == "release" or series == "unchanged"
                    else (n if axis in ("role", "absence") else 0)
                )
                require(
                    row["exact"] == exact
                    and row["supported"]
                    == (exact if series == "unchanged" else n if axis == "absence" else 0)
                    and not (row["ungrounded_grants"] or row["abstentions"]),
                    where + ": constant reply",
                )
        unions(groups, members, loc)
    return len(members) * len(policies)


def cross_series(data, primary, calls, plan):
    require(
        set(calls) == set(plan["policies"]) and all(map(count, calls.values())), "dispatch inventory"
    )
    for p in calls:
        ref = data["matched_reference"][p]
        for tag, r in ref.items():
            loc = f"matched_reference/{p}/{tag}"
            parent = data[primary][p][tag]
            subset(r, parent, loc)
            require(all(r[k] <= parent[k] for k in ADDITIVE), loc + ": not a primary subset")
            for variant in NOISE[1:]:
                v = data[variant][p][tag]
                require(v["justified_grants"] == r["justified_grants"], loc + ": nuisance truth")
                if p == "sparse" and variant == "expired_notice":
                    require(v == r, loc + ": identical sparse projection")
        sizes = [
            v[p]["all"]["distinct_calls"]
            for name, v in data.items()
            if name != "matched_reference" and not (p == "sparse" and name == "expired_notice")
        ]
        require(max(sizes) <= calls[p] <= sum(sizes), p + ": distinct dispatch union")

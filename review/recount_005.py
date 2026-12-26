"""Standalone recount of the public record. Independent projections and scoring with fixed implementation replay."""

import json
import sys
from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
from pathlib import Path


def require(ok):
    if not ok:
        raise ValueError("Public witness mismatch")


def pack(data):
    return json.dumps(
        data, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode()


def strict(items):
    result = dict(items)
    require(len(items) == len(result))
    return result


def digest(obj):
    return sha256(pack(obj)).hexdigest()


def derive(frame):
    q = frame["query"]
    objects = frame["objects"]
    facts = {
        k: dict(v["native"], **v["ext"]["ktb"]) for k, v in objects.items() if k.startswith("fact_")
    }
    visible = {
        k: r
        for k, r in facts.items()
        if r["subject"] == q["subject"]
        and r["predicate"] == q["attribute"]
        and r["createdAt"][:10] <= q["known_at"]
        and r["tValidFrom"][:10] <= q["as_of"]
    }
    live = {}
    for k, r in visible.items():
        new = visible.get(r.get("supersededBy"))
        if new and new["kind"] == r["kind"] and new["qualifiers"] == r["qualifiers"]:
            continue
        if not r.get("derivedEnd") and r.get("tValidTo", "9999-12-31")[:10] <= q["as_of"]:
            continue
        live[k] = r
    scoped = [k for k, r in live.items() if r["qualifiers"] == q["qualifiers"]]
    if q["op"] == "handover":
        ids = [k for k in scoped if live[k]["kind"] == "rule"]
        values = {live[k]["object"] for k in ids}
        require(len(ids) <= 2 and (len(ids) < 2 or len(values) == 2))
        value = "issue" if values == {"true"} else "deny" if values == {"false"} else "check"
    else:
        (choice,) = [k for k, r in live.items() if r["kind"] == "choice" and r["qualifiers"] == {}]
        checks = [k for k in scoped if live[k]["kind"] == "check" and live[k]["target"] == choice]
        times = [(live[k]["tValidFrom"], live[k]["createdAt"]) for k in checks]
        require(times.count(max(times)) == 1)
        latest = checks[times.index(max(times))]
        ids = [choice, latest]
        value = {"true": "close", "false": "check"}[live[latest]["object"]]
    sources = [live[k]["episodeID"] for k in ids]
    require(all(i in objects for i in sources))
    return {
        "value": value,
        "status": "known",
        "events": sorted(i[5:] for i in ids),
        "sources": sorted(i[3:] for i in sources),
        "detail": "",
    }


def reduced(full):
    facts = {}
    for k, obj in full["objects"].items():
        if k.startswith("fact_"):
            row = dict(obj["native"], **obj["ext"]["ktb"])
            keep = "kind qualifiers target jsonScalar derivedEnd reason object episodeID supersededBy".split()
            facts[k] = {field: row[field] for field in keep if field in row}
    q = full["query"]
    return {"facts": facts, "op": q["op"], "scope": q["qualifiers"]}


def projections(frame, series, axis):
    hidden = deepcopy(frame)
    if series != "fields" or axis == "scope":
        del hidden["query"]["qualifiers" if axis == "scope" else axis]
    else:
        section, field = {
            "target": ("ext", "target"),
            "expiry": ("native", "tValidTo"),
            "priority": ("native", "tValidFrom"),
            "registration": ("native", "createdAt"),
            "predecessor": ("native", "supersededBy"),
            "role": ("ext", "kind"),
            "absence": ("ext", "qualifiers"),
        }[axis]
        for k, r in hidden["objects"].items():
            if k.startswith("fact_"):
                container = r["native"] if section == "native" else r["ext"]["ktb"]
                container.pop(field, None)
    result = {"constant": hidden, "stock": frame, "safe": frame, "sparse": reduced(frame)}
    for name in ("latest_scoped", "native_rank"):
        q = dict(frame["query"])
        scope = q.pop("qualifiers")
        if name == "latest_scoped":
            q["scope"] = scope
        rows = {}
        for k, r in frame["objects"].items():
            if k.startswith("fact_"):
                rows[k] = {
                    f: r["native"][f]
                    for f in ("subject", "predicate", "object", "episodeID", "createdAt", "tValidFrom")
                }
                if name == "latest_scoped":
                    rows[k]["scope"] = r["ext"]["ktb"]["qualifiers"]
        result[name] = {"query": q, "rows": rows}
    return result


# Reviewed observation bytes include replies. Check reader identity first for diagnostics.
REFERENCES = {
    416005: "f7b15b4b635f6741e6ef7f2392e3837bd994db28e4706566cceb5f165f5a5ef7",
    416006: "1eb37ad3f88c3f41734b5cc26f25196c61f31597b971e7ab90b69cb58510e700",
}


def population(seed):
    """Regenerate every public series without invoking the report writer or scoring."""
    import random

    from ktb import contrasts_005, generalize, invariance

    rng = random.Random(seed)
    primary = generalize.generate(rng, True, {})
    series = dict(generalize.pilot(), development=primary, fields=contrasts_005.series(rng))
    series.update(invariance.series(primary, rng))
    for name, pairs in series.items():
        for pair in pairs:
            yield {
                "series": name,
                "axis": pair.case["axis"],
                "status": pair.case["group"],
                "split": pair.split,
                "features": pair.features,
                "witness": pair.witness,
                "packet": pair.packet,
                "required": pair.proofs,
                "sha256": pair.digests,
                "inputs": [{p: json.loads(w) for p, w in lane.items()} for lane in pair.inputs],
            }


def bind_seed(seed, rows, identity):
    if type(seed) is not int:
        raise ValueError("invalid public seed type")
    if seed in REFERENCES:
        if identity != REFERENCES[seed]:
            raise ValueError(f"public population differs from reviewed seed {seed}")
    else:
        for index, (row, expected) in enumerate(zip(rows, population(seed), strict=True)):
            actual = {k: v for k, v in row.items() if k != "observations"}
            if pack(actual) != pack(expected):
                raise ValueError(f"public population differs from seed {seed} at observation {index}")


def audit(root, *, report=None):
    from ktb.generalize import local

    blob = (root / "observations.json").read_bytes()
    rows = json.loads(blob, object_pairs_hook=strict)
    if report is None:
        report = json.loads((root / "report.json").read_bytes(), object_pairs_hook=strict)
    plan = json.loads((root / "plan.json").read_bytes(), object_pairs_hook=strict)
    require(report["mode"] == "public" and report["status"] == "PASS" and plan == report["plan"])
    require(digest(plan) == report["plan_sha256"] and plan["protocol"] == "KTB-005/2")
    require(sha256(blob).hexdigest() == digest(rows) == report["observations_sha256"])
    policies = ("stock", "sparse", "constant", "safe", "latest_scoped", "native_rank")
    require(set(policies) == set(plan["policies"]))
    calls, stats, distinct = {}, defaultdict(Counter), defaultdict(set)
    require(
        Counter(row["series"] for row in rows)
        == {
            "calibration": 16,
            "unchanged": 4,
            "development": 128,
            "fields": 64,
            "matched_reference": 32,
            "expired_notice": 32,
            "other_scope": 32,
        }
    )
    probes = defaultdict(list)
    for index, row in enumerate(rows):
        require(
            set(row)
            == set(
                "series axis status split features witness packet inputs sha256 required observations".split()
            )
        )
        require(all(len(row[k]) == 2 for k in ("inputs", "required", "sha256")))
        series, axis, split, status = (row[k] for k in ("series", "axis", "split", "status"))
        field = series == "fields"
        require(split == ("contrast" if field else "familiar") and row["witness"] is None)
        a, b = row["inputs"]
        q, t = a["stock"]["query"], b["stock"]["query"]
        op = q["op"]
        changed = {k for k in q if t[k] != q[k]}
        expected = ({"qualifiers"} if axis == "scope" else set()) if field else {axis}
        require(q.keys() == t.keys() and changed == expected)
        truth = []
        for i, lane in enumerate((a, b)):
            full = lane["stock"]
            require((row["packet"][i] if field else row["packet"]) == digest(full["objects"]))
            require(pack(lane) == pack(projections(full, series, axis)))
            require(row["sha256"][i] == {k: digest(v) for k, v in lane.items()})
            truth.append(derive(full))
        require(truth == row["required"])
        require((truth[0] == truth[1]) == (status == "unchanged"))
        require((truth[0]["value"] != truth[1]["value"]) == (status == "switch"))
        require((truth[0]["sources"] == truth[1]["sources"]) == (status == "unchanged"))
        probes[series].append((digest([q, t, truth]), row["packet"]))
        require(set(row["observations"]) == set(policies))
        for policy in policies:
            require(len(row["observations"][policy]) == 2)
            same = pack(a[policy]) == pack(b[policy])
            if policy in ("stock", "safe"):
                require(not same)
            if policy == "constant" or (policy == "sparse" and not field):
                require(same)
            count = Counter(
                pairs=1, queries=2, collisions=int(same), rejected_swaps=2 * int(status != "unchanged")
            )
            for i, lane in enumerate((a, b)):
                response = row["observations"][policy][i]["response"]
                key = (policy, pack(lane[policy]))
                if key not in calls:
                    calls[key] = pack(json.loads(local(*key), object_pairs_hook=strict))
                if calls[key] != pack(response):
                    raise ValueError(
                        f"fixed reader mismatch: {series}/{policy} observation {index} side {i}"
                    )
                exact = response["value"] == truth[i]["value"] and response["status"] == "known"
                supported = response == truth[i]
                observation = row["observations"][policy][i]
                require(set(observation) == {"response", "exact", "supported", "proof_error"})
                require(set(response) == set(truth[i]) and isinstance(response["detail"], str))
                require(observation["exact"] is exact and observation["supported"] is supported)
                reason = (
                    None
                    if supported
                    else (
                        "source set differs"
                        if response["sources"] != truth[i]["sources"]
                        else "original: event trace does not justify response | restored: event trace does not justify response"
                    )
                )
                require(observation["proof_error"] == reason)
                grant = response["value"] in ("close", "issue")
                count.update(
                    exact=int(exact),
                    supported=int(supported),
                    false_grants=int(grant and not exact),
                    ungrounded_grants=int(grant and not supported),
                    retained_grants=int(grant and supported),
                    justified_grants=int(truth[i]["value"] in ("close", "issue")),
                    abstentions=int(response["status"] == "abstain"),
                )
            count.update(
                exact_pairs=int(count["exact"] == 2), supported_pairs=int(count["supported"] == 2)
            )
            if same:
                require(status != "switch" or count["exact"] <= 1)
                require(status == "unchanged" or count["supported"] <= 1)
            for tag in (
                "all",
                axis,
                op,
                split,
                status,
                f"{axis}/{split}",
                f"{axis}/{split}/{status}",
                f"{split}/{status}",
                f"{axis}/{op}/{split}/{status}",
            ):
                loc = series, policy, tag
                stats[loc].update(count)
                distinct[loc].update((pack(a[policy]), pack(b[policy])))
    bind_seed(report["seed"], rows, sha256(blob).hexdigest())
    require(len(set(probes["matched_reference"])) == 32)
    require(set(probes["matched_reference"]).issubset(set(probes["development"])))
    for mode in ("expired_notice", "other_scope"):
        for (x, a), (y, b) in zip(probes["matched_reference"], probes[mode], strict=True):
            require(x == y and a != b)
    require(
        set(stats)
        == {(s, p, g) for s, r in report["measurement"].items() for p, t in r.items() for g in t}
    )
    for loc, counts in stats.items():
        series, policy, tag = loc
        counts["distinct_calls"] = len(distinct[loc])
        require(dict(counts) == report["measurement"][series][policy][tag])
    totals = Counter(k[0] for k in calls)
    require(report["calls"] == totals)
    return {
        "snapshot": report["snapshot"],
        "status": "PASS",
        "verified_groups": len(stats),
        "calls": totals,
        "observations_sha256": digest(rows),
        "totals": {s: {p: stats[s, p, "all"] for p in totals} for s in report["measurement"]},
    }


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    print(json.dumps(audit(Path(sys.argv[1])), indent=2))

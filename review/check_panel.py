"""Reconcile KTB-005/2 aggregates and bind them to the running source tree.

This validates arithmetic and provenance only. It cannot attest an isolated process.
"""

import argparse
import json
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import product
from pathlib import Path

AXES = ("as_of", "known_at", "subject", "attribute")
OPERATIONS = ("handover", "release")
POLICIES = ("stock", "sparse", "constant", "safe", "latest_scoped", "native_rank")
FIELD_OPS = dict.fromkeys(("target", "expiry", "priority", "registration"), "release") | dict.fromkeys(
    ("scope", "predecessor", "role", "absence"), "handover"
)


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def strict(items):
    result = dict(items)
    require(len(items) == len(result), "duplicate key")
    return result


def pack(obj):
    return json.dumps(
        obj, sort_keys=True, allow_nan=False, ensure_ascii=False, separators=(",", ":")
    ).encode()


def hash_file(path):
    return sha256(path.read_bytes()).hexdigest()


def inspect(root, *, require_private=False):
    report = json.loads((root / "report.json").read_bytes(), object_pairs_hook=strict)
    if require_private:
        require(report["mode"] == "private", "fresh private mode required")
    plan = report["plan"]
    require(
        report["status"] == "PASS" and report["attempts"] == 1 and not report["failures"],
        "incomplete result",
    )
    require(
        pack(plan) == (root / "plan.json").read_bytes()
        and hash_file(root / "plan.json") == report["plan_sha256"],
        "plan drift",
    )
    require(plan["protocol"] == "KTB-005/2" and report["sdk"] == "0.5.0", "unsupported profile")
    base = Path(__file__).resolve().parents[1]
    require(
        (root / "plan.json").read_bytes() == (base / "runs" / "public-005" / "plan.json").read_bytes(),
        "unrecognized plan",
    )
    require(report["report_version"] == 6 and report["core"] == "0.5.1", "revision mismatch")
    core = {p.name: hash_file(p) for p in (base / "ktb").glob("*.py")}
    require(core == plan["components"], "module drift")
    core["suite.sha256"] = hash_file(base / "ktb" / "suite.sha256")
    require(sha256(pack(core)).hexdigest() == report["snapshot"], "snapshot mismatch")
    mode = report["mode"]
    primary = {"audit": "simulation", "private": "fresh", "public": "development"}[mode]
    if mode == "private":
        require(report["isolation"] == "PASS" and "seed" not in report, "private isolation missing")
        require(
            {p.name for p in root.iterdir()} == {"summary.md", "report.json", "plan.json"},
            "private inventory",
        )
        allowed = {
            "core",
            "report_version",
            "snapshot",
            "python",
            "sdk",
            "adapter_sha256",
            "mapping_sha256",
            "failures",
            "mode",
            "status",
            "isolation",
            "attempts",
            "construction",
            "plan",
            "plan_sha256",
            "elapsed_seconds",
            "witnesses",
            "measurement",
            "calls",
        }
        require(set(report) == allowed, "unexpected private details")
    else:
        require(
            type(report.get("seed")) is int and report["isolation"] == "NOT_RUN", "local mode mismatch"
        )
    strata = ("familiar",) if mode == "public" else ("familiar", "held_out")
    counts = report["construction"]
    require(
        counts["cells"] == 64
        and counts["accepted"] == 128
        and counts["attempts"] <= 256
        and counts["attempts"] == counts["accepted"] + sum(counts["rejections"].values()),
        "construction",
    )
    w = Counter(report["witnesses"])
    require(
        set(w) <= {m + "/" + t for m in ("chain-late", "superseded-target") for t in ("action", "proof")}
        and all(type(v) is int and v >= 0 for v in w.values()),
        "witness inventory",
    )
    for mechanism in ("chain-late", "superseded-target"):
        require(
            w[mechanism + "/action"] + w[mechanism + "/proof"] == (0 if mode == "public" else 32),
            "witnesses",
        )
    data = report["measurement"]
    require(
        set(data)
        == {primary, "fields", "matched_reference", "other_scope", "expired_notice"}
        | ({"unchanged", "calibration"} if mode == "public" else set()),
        "measurement plan",
    )
    expected = {
        primary: 128,
        "fields": 64,
        "matched_reference": 32,
        "expired_notice": 32,
        "other_scope": 32,
        "calibration": 16,
        "unchanged": 4,
    }
    totals = {}
    checked = 0
    for series, policies in data.items():
        require(set(policies) == set(POLICIES), "policies")
        totals[series] = {}
        for p, groups in policies.items():
            total = groups["all"]
            require(total["pairs"] == expected[series], "pair count")
            if p in ("stock", "safe"):
                require(
                    total["supported"] == total["queries"] and total["ungrounded_grants"] == 0,
                    "reference error",
                )
            if series == primary:
                for a, o, s, k in product(AXES, OPERATIONS, strata, ("switch", "stable")):
                    require(groups["/".join([a, o, s, k])]["pairs"] == 8 // len(strata), "query cell")
            if series == "fields":
                for a, op in FIELD_OPS.items():
                    require(groups[a]["pairs"] == 8, "field balance")
                    for kind in ("switch", "stable"):
                        n = (8 if kind == "switch" else 0) if a in ("role", "absence") else 4
                        require(
                            groups.get("/".join((a, op, "contrast", kind)), {}).get("pairs", 0) == n,
                            "field cell",
                        )
            rebuilt = defaultdict(Counter)
            for tag, row in groups.items():
                if tag.count("/") != 3:
                    continue
                a, o, s, k = tag.split("/")
                for t in ("all", a, o, s, k, a + "/" + s, a + "/" + s + "/" + k, s + "/" + k, tag):
                    rebuilt[t].update(
                        {key: value for key, value in row.items() if key != "distinct_calls"}
                    )
            require(set(rebuilt) == set(groups), "group inventory")
            for tag, row in groups.items():
                require(
                    dict(rebuilt[tag])
                    == {key: value for key, value in row.items() if key != "distinct_calls"},
                    "total drift",
                )
                n = row["pairs"]
                require(
                    all(type(v) is int and v >= 0 for v in row.values())
                    and row["queries"] == 2 * n
                    and row["rejected_swaps"] == (0 if series == "unchanged" else 2 * n)
                    and row["retained_grants"] <= row["supported"] <= row["exact"] <= 2 * n
                    and row["false_grants"] <= row["ungrounded_grants"]
                    and row["exact"] + row["false_grants"] <= 2 * n
                    and row["distinct_calls"] <= 2 * n,
                    "accounting",
                )
                if (
                    series == "fields"
                    and tag.split("/")[0] in ("target", "predecessor", "expiry", "role")
                    and p in ("latest_scoped", "native_rank")
                ):
                    require(row["collisions"] == n, "unexpected ranking signal")
                if p == "constant" or (p == "sparse" and series != "fields"):
                    require(row["collisions"] == n, "mask collision")
                if row["collisions"] == n and series != "unchanged":
                    require(row["supported"] <= n and not row["supported_pairs"], "trace ceiling")
                    if tag.split("/")[-1] == "switch":
                        require(row["exact"] <= n and not row["exact_pairs"], "decision ceiling")
                checked += 1
            totals[series][p] = total
    require(set(report["calls"]) == set(POLICIES), "dispatch inventory")
    for p in POLICIES:
        sizes = [v[p]["distinct_calls"] for v in totals.values()]
        require(
            max(sizes)
            <= report["calls"][p]
            <= sum(sizes) - totals["matched_reference"][p]["distinct_calls"],
            "distinct dispatch count",
        )
    return {
        "status": "PASS",
        "mode": mode,
        "snapshot": report["snapshot"],
        "groups": checked,
        "report_sha256": hash_file(root / "report.json"),
        "totals": totals,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--require-private", action="store_true", help="Require a new isolated KTB-005/2 aggregate."
    )
    args = parser.parse_args()
    print(
        json.dumps(inspect(args.folder, require_private=args.require_private), indent=2, sort_keys=True)
    )

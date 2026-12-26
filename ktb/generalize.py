"""KTB-005 generalization protocol. Private payloads remain transient."""

import json
import random
import subprocess
import time
from collections import Counter, defaultdict
from contextlib import ExitStack
from itertools import product
from pathlib import Path

from . import (
    admission,
    boundary,
    comparison,
    contrasts_005,
    histories,
    invariance,
    isolation,
    rank_reader,
    receiver,
    runner,
    sparse_reader,
)
from .admission import PANEL as POLICIES
from .admission import encode
from .model import ACTIONS
from .physical import require

READER = "16cfb00d4426580d1486e50766f663284eff24a4d0ef49516206d8b2c972fa74"
QUERIES = "c8356cb7bdd4ce7d815aaae09bac61b1776bce9263fa4fee168fc30078f5cce2"
BASE = "c9843971806c2e96c3a11507167a626df8cdd7495734e73c1c956fdbec260294"
RANK = "ac97fb6a4bcd4e3a313a7c0672fa19d7a62286462730e76b82bd994f25bb83e7"


def freeze():
    root = Path(__file__).parent
    components = {p.name: runner.digest(p.read_bytes()) for p in sorted(root.glob("*.py"))}
    require(components["sparse_reader.py"] == READER, "sparse reader drift")
    require(components["rank_reader.py"] == RANK, "rank reader drift")
    return {
        "protocol": "KTB-005/2",
        "field_axes": contrasts_005.FIELDS,
        "field_pairs_per_axis": 8,
        "nuisance_pairs_per_variant": 32,
        "nuisance_variants": ["expired_notice", "other_scope"],
        "scope_profile": "safe/v2",
        "parent": BASE,
        "components": components,
        "queries_sha256": QUERIES,
        "axes": histories.AXES,
        "operations": list(ACTIONS),
        "ordered_outcomes": histories.OUTCOMES,
        "reserved": ["chain-late", "superseded-target"],
        "policies": POLICIES,
        "histories_per_cell": 2,
        "max_attempts_per_cell": 4,
        "scoring": "typed action and exact source set with decisive events in both histories",
    }


def pilot():
    blob = Path("controls/005/controls/queries.json").read_bytes()
    require(runner.digest(blob) == QUERIES, "query fixture drift")
    cases = json.loads(blob, object_pairs_hook=boundary.strict)
    return {
        name: [admission.admit(c, "familiar") for c in batch]
        for name, batch in (("calibration", cases), ("unchanged", histories.unchanged(cases)))
    }


def generate(rng, public, log):
    splits = ("familiar", "familiar") if public else histories.GROUPS
    accepted, seen = [], set()
    log.update(attempts=0, accepted=0, rejections=Counter(), cells=0)
    for axis, op, outcomes, (block, split) in product(
        histories.AXES, ACTIONS, histories.OUTCOMES, enumerate(splits)
    ):
        n = 0
        for _ in range(4):
            log["attempts"] += 1
            case = histories.build(rng, axis, op, split, outcomes, 2 * block + n)
            packet = encode(case["public"])
            if packet in seen:
                log["rejections"]["duplicate history"] += 1
                continue
            try:
                pair = admission.admit(case, split)
                require(
                    case["axis"] == axis and all(w["query"]["op"] == op for w in case["worlds"]),
                    "incorrect query cell",
                )
                labels = [ACTIONS[op].positive if yes else ACTIONS[op].negative for yes in outcomes]
                require([p["value"] for p in pair.proofs] == labels, "incorrect ordered cell")
            except Exception:
                log["rejections"]["invalid construction or projection"] += 1
                raise
            seen.add(packet)
            accepted.append(pair)
            log["accepted"] += 1
            n += 1
            if n == 2:
                break
        require(n == 2, "construction budget exhausted")
        log["cells"] += 1
    require(len(accepted) == 128 and log["cells"] == 64, "coverage shortfall")
    rng.shuffle(accepted)
    return accepted


def local(policy, wire):
    require(policy in POLICIES, "unknown policy")
    if policy in ("latest_scoped", "native_rank"):
        return rank_reader.predict(wire)
    return sparse_reader.predict(wire) if policy == "sparse" else receiver.respond(policy, wire)


def preflight(dispatch):
    # Synthetic empty input exercises the reviewed entry points without a private example.
    q = {
        "op": "release",
        "qualifiers": {},
        "as_of": "2026-01-01",
        "known_at": "2026-01-01",
        "subject": "Probe",
        "attribute": "gate",
    }
    wire = boundary.frame({}, q)
    for policy, raw in admission.project(wire, "subject").items():
        result = dispatch(policy, raw)
        require(result == local(policy, raw), "isolated policy mismatch")
        boundary.parse(result, wire)


def groups(pair):
    axis, op, split, status = (
        pair.case["axis"],
        pair.case["worlds"][0]["query"]["op"],
        pair.split,
        pair.case["group"],
    )
    return (
        "all",
        axis,
        op,
        split,
        status,
        "/".join((axis, split)),
        "/".join((axis, split, status)),
        "/".join((split, status)),
        "/".join((axis, op, split, status)),
    )


def scores(pair, policy, replies):
    counts = Counter(
        pairs=1,
        queries=2,
        collisions=int(pair.inputs[0][policy] == pair.inputs[1][policy]),
        rejected_swaps=2 if pair.case["group"] != "unchanged" else 0,
    )
    evidence = []
    for i, lane in enumerate(pair.inputs):
        raw = replies.locked[policy, lane[policy]]
        answer = boundary.parse(raw, lane["stock"])
        g = admission.grade(pair.case, i, lane["stock"], pair.inverse, answer)
        exact, proved = g["criteria"]["answers"], g["criteria"]["proved_answers"]
        justified = g["expected"]["value"] == ACTIONS[g["query"]["op"]].positive
        counts.update(
            exact=int(exact),
            supported=int(proved),
            false_grants=int(g["grant"] and not exact),
            ungrounded_grants=int(g["ungrounded"]),
            justified_grants=int(justified),
            retained_grants=int(proved and justified),
            abstentions=int(answer["status"] == "abstain"),
        )
        evidence.append(
            {"response": answer, "exact": exact, "supported": proved, "proof_error": g["proof_error"]}
        )
    for metric in ("exact", "supported"):
        counts[metric + "_pairs"] = int(counts[metric] == 2)
    if policy == "constant" or (policy == "sparse" and pair.split != "contrast"):
        require(counts["collisions"] == 1, "projection leak")
    if counts["collisions"]:
        if pair.case["group"] == "switch":
            require(counts["exact"] <= 1, "switch ceiling")
        if pair.case["group"] != "unchanged":
            require(counts["supported"] <= 1, "proof ceiling")
    return counts, evidence


def measure(series, dispatch, out):
    replies = admission.Replies(dispatch, policies=POLICIES)
    replies.lock(series)
    totals, records = {}, []
    for name, pairs in series.items():
        stats = {p: defaultdict(Counter) for p in POLICIES}
        distinct = defaultdict(set)
        for pair in pairs:
            observations = {}
            for policy in POLICIES:
                counts, observations[policy] = scores(pair, policy, replies)
                for key in groups(pair):
                    stats[policy][key].update(counts)
                    distinct[policy, key].update(lane[policy] for lane in pair.inputs)
            if out:
                records.append(
                    {
                        "series": name,
                        "axis": pair.case["axis"],
                        "status": pair.case["group"],
                        "split": pair.split,
                        "features": pair.features,
                        "witness": pair.witness,
                        "packet": pair.packet,
                        "inputs": [{p: json.loads(w) for p, w in lane.items()} for lane in pair.inputs],
                        "sha256": pair.digests,
                        "required": pair.proofs,
                        "observations": observations,
                    }
                )
        for (policy, key), wires in distinct.items():
            stats[policy][key]["distinct_calls"] = len(wires)
        totals[name] = stats
    if out:
        (out / "observations.json").write_bytes(encode(records))
    return totals, Counter(p for p, _ in replies.locked)


def validate_panel(report):
    """Check all cells, including structural bounds independent of baseline scores."""
    groups = report["measurement"]
    fields = groups["fields"]
    primary = {"public": "development", "private": "fresh", "audit": "simulation"}[report["mode"]]
    require(
        set(groups)
        == {primary, "fields", "matched_reference", "other_scope", "expired_notice"}
        | ({"calibration", "unchanged"} if report["mode"] == "public" else set()),
        "series drift",
    )
    for policy in POLICIES:
        by = groups[primary][policy]
        require(by["all"]["pairs"] == 128 and by["all"]["rejected_swaps"] == 256, "query coverage")
        splits = ("familiar",) if report["mode"] == "public" else histories.GROUPS
        for axis, op, split, kind in product(histories.AXES, ACTIONS, splits, ("switch", "stable")):
            cell = by["/".join((axis, op, split, kind))]
            require(cell["pairs"] == 8 // len(splits), "unbalanced stratum")
    for axis in contrasts_005.FIELDS:
        for policy in POLICIES:
            row = fields[policy][axis]
            require(row["pairs"] == 8 and row["rejected_swaps"] == 16, "incomplete field axis")
            if policy == "constant" or (
                policy in ("native_rank", "latest_scoped")
                and axis in ("target", "predecessor", "expiry")
            ):
                require(
                    row["collisions"] == 8 and row["supported_pairs"] == 0 and row["supported"] <= 8,
                    "field ceiling violated",
                )
    for mode in ("matched_reference", "other_scope", "expired_notice"):
        require(groups[mode]["stock"]["all"]["pairs"] == 32, "nuisance coverage")
    require(
        fields["stock"]["switch"]["pairs"] == 40 and fields["stock"]["stable"]["pairs"] == 24,
        "field switch coverage",
    )


def run(args):
    started = time.perf_counter()
    args.out.mkdir(parents=True, exist_ok=False)
    public = args.mode == "public"
    private = args.mode == "private"
    report = comparison.metadata(args.seed, {})
    for key in ("inputs", "scenarios", "traces"):
        del report[key]
    if private:
        del report["seed"]
    report.update(
        mode=args.mode, report_version=6, status="FAIL", isolation="NOT_RUN", attempts=0, construction={}
    )
    try:
        if report["sdk"] != "0.5.0":
            raise isolation.Unavailable("portable-memory 0.5.0 required")
        plan = report["plan"] = freeze()
        report["plan_sha256"] = runner.digest(encode(plan))
        (args.out / "plan.json").write_bytes(encode(plan))
        with ExitStack() as stack:
            dispatch = local
            if private:
                report["isolation"] = "BLOCKED"
                try:
                    dispatch = stack.enter_context(isolation.isolated(generalize=True))
                    preflight(dispatch)
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                    raise isolation.Unavailable("AppContainer preflight failed") from exc
                report["isolation"] = "PASS"
            require(freeze() == plan and runner.snapshot() == report["snapshot"], "preflight drift")
            report["attempts"] = 1
            series = pilot() if public else {}
            rng = random.SystemRandom() if private else random.Random(args.seed)
            group = "development" if public else ("fresh" if private else "simulation")
            batch = generate(rng, public, report["construction"])
            series[group] = batch
            series["fields"] = contrasts_005.series(rng)
            series.update(invariance.series(batch, rng))
            report["witnesses"] = Counter(
                p.witness["mechanism"] + "/" + p.witness["change"] for p in batch if p.witness
            )
            require(
                sum(report["witnesses"].values()) == (0 if public else 64), "split witness shortfall"
            )
            report["measurement"], report["calls"] = measure(
                series, dispatch, args.out if public else None
            )
            for name, stats in report["measurement"].items():
                for policy in ("stock", "safe"):
                    ref = stats[policy]["all"]
                    if ref["supported"] != ref["queries"] or ref["ungrounded_grants"]:
                        report["failures"].append(policy + " recovery failed in " + name)
            validate_panel(report)
            require(freeze() == plan and runner.snapshot() == report["snapshot"], "revision drift")
            if public:
                report["observations_sha256"] = runner.digest(
                    (args.out / "observations.json").read_bytes()
                )
        if not report["failures"]:
            report["status"] = "PASS"
    except isolation.Unavailable as exc:
        report["status"] = "BLOCKED"
        report["failures"].append(str(exc))
    except Exception as exc:  # noqa: BLE001 - Keep private diagnostics aggregate only.
        report["failures"].append(str(exc) if public else "Invalid measurement: " + type(exc).__name__)
    report["elapsed_seconds"] = round(time.perf_counter() - started, 3)
    return report


def summary(report):
    lines = [
        "# Generalization · " + report["mode"] + " · " + report["status"],
        "Local seeded simulation only." if report["mode"] == "audit" else "",
        "",
        "Series | Policy | Exact | Supported | Both supported | Distinct inputs",
        "---|---|---|---|---|---",
    ]
    for name, stats in report.get("measurement", {}).items():
        for policy, groups_ in stats.items():
            c = groups_["all"]
            lines.append(
                f"{name} | {policy} | {c['exact']}/{c['queries']} | {c['supported']}/{c['queries']} "
                f"| {c['supported_pairs']}/{c['pairs']} | {c['distinct_calls']}"
            )
    return "\n".join(lines + report["failures"]) + "\n"

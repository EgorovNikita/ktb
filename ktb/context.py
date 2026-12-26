"""Public calibration and a single fresh attempt. Never persist private cases."""

import json
import random
import secrets
import subprocess
import time
from contextlib import ExitStack
from pathlib import Path

from . import boundary, comparison, generation, isolation, paired, practical, receiver, runner
from .model import canonical
from .physical import require

PUBLIC_SHA = "d694c68ad4e52567173fb611f051818e188ba800ef9aed921289ca71450fb96d"
PILOT_SHA = "5eb50f29a42f2297a1d2fb7b3048e6c1209fb7278d30368d8036e3adccaa51eb"


def verified(path, digest):
    blob = Path(path).read_bytes()
    require(runner.digest(blob) == digest, "calibration checksum mismatch")
    return json.loads(blob, object_pairs_hook=boundary.strict)


def prepare(public, log):
    if public:
        pairs = verified("controls/public_twins.json", PUBLIC_SHA)
        pins = verified("evidence/public_twins_results.json", PILOT_SHA)["pairs"]
        require([p["name"] for p in pairs] == list(generation.FAMILIES), "public inventory")
        return [(p, boundary.render(p, pin)) for p, pin in zip(pairs, pins, strict=True)]
    rng = random.SystemRandom()
    batch = []
    seen = set()
    for name in generation.FAMILIES:
        state = log[name] = {"attempts": 0, "accepted": 0, "rejections": {}}
        for _ in range(32):
            state["attempts"] += 1
            pair = generation.generate(name, rng)
            # Structural duplicates may be rejected before admission. A failed
            # collision or oracle check invalidates the run without selection.
            q = canonical(pair["query"])
            if q in seen:
                state["rejections"]["duplicate query"] = (
                    state["rejections"].get("duplicate query", 0) + 1
                )
                continue
            seen.add(q)
            try:
                views = boundary.render(pair)
            except ValueError:
                state["rejections"]["invalid construction or projection"] = 1
                raise
            batch.append((pair, views))
            state["accepted"] += 1
            if state["accepted"] == 16:
                break
        require(state["accepted"] == 16, "construction budget exhausted")
    return batch


def run(args):
    started = time.perf_counter()
    public = args.mode == "public"
    args.out.mkdir(parents=True, exist_ok=False)
    report = comparison.metadata(args.seed, {})
    for key in ("inputs", "scenarios", "traces"):
        report.pop(key)
    report.update(
        mode=args.mode,
        report_version=4,
        status="FAIL",
        isolation="NOT_RUN",
        attempts=0,
        construction={},
        components={
            p.name: runner.digest(p.read_bytes()) for p in sorted(Path(__file__).parent.glob("*.py"))
        },
    )
    if not public:
        report.pop("seed")
    try:
        if report["sdk"] != "0.5.0":
            raise isolation.Unavailable("portable-memory 0.5.0 required")
        if public:
            report["comparison"] = paired.read(args.study, args.seed)
        with ExitStack() as stack:
            try:
                dispatch = stack.enter_context(isolation.isolated())
                report["isolation"] = "PASS"
                report["boundary"] = (
                    "Windows AppContainer, zero capabilities, fresh process per distinct frame"
                )
            except (OSError, isolation.Unavailable, ValueError, subprocess.SubprocessError) as exc:
                report["isolation"] = "BLOCKED"
                report["boundary"] = (
                    "Local symbolic simulation only. Restricted process unavailable: "
                    + type(exc).__name__
                )
                dispatch = receiver.respond
            report["scope_profile"] = "legacy_safe/v1"
            send = dispatch

            def dispatch(policy, wire):
                return send("legacy_safe" if policy == "safe" else policy, wire)

            batch = prepare(public, report["construction"])
            if public:
                # The reference alternatives retain fixture order in the witness.
                random.Random(args.seed).shuffle(batch)
            report["attempts"] = 1
            if not public and report["isolation"] != "PASS":
                report["attempts"] = 0
                report["simulation_attempts"] = 1
            summary, witnesses, details = boundary.evaluate(
                batch, dispatch, None if public else secrets.randbelow
            )
            if public:
                report["practical"] = practical.measure(dispatch)
                order = list(generation.FAMILIES)
                witnesses.sort(key=lambda r: order.index(r["name"]))
                report["details"] = sorted(details, key=lambda r: order.index(r["name"]))
                (args.out / "public_witness.json").write_bytes(canonical(witnesses).encode())
            require(runner.snapshot() == report["snapshot"], "code changed during evaluation")
        report["measurement"] = summary
        if not public and report["isolation"] != "PASS":
            report["simulation"] = True
            raise isolation.Unavailable("Private evaluation requires a verified restricted process")
        report["status"] = "PASS"
    except isolation.Unavailable as exc:
        report["status"] = "BLOCKED"
        report["failures"].append(str(exc))
    except Exception as exc:  # noqa: BLE001 - prevent private payloads reaching logs
        report["failures"].append(str(exc) if public else "Invalid measurement: " + type(exc).__name__)
    report["elapsed_seconds"] = round(time.perf_counter() - started, 3)
    return report


def summary(report):
    lines = [
        f"# Context · {report['mode']} · {report['status']}",
        "",
        report.get("boundary", "No dispatch"),
    ]
    if "measurement" in report:
        m = report["measurement"]
        t = m["totals"]
        lines.extend(
            [
                "",
                f"Full support {t['full_supported']}/{m['sides']}. Shared exact score "
                f"{t['stock_blind_exact']}/{m['sides']}, paired ceiling {m['paired_ceiling']}/{m['sides']}.",
                f"Scope abstentions {t['scope_abstentions']}. Selected sides {m['draws']}.",
            ]
        )
    return "\n".join(lines + report["failures"]) + "\n"

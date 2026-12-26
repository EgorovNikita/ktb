"""KTB-007/1. Only 'run --live' may start inference. No command downloads weights."""

import argparse
import http.client
import subprocess
import sys
import time
from pathlib import Path

from ktb.represent.cli import ROOT

from . import ledger, panel
from .panel import need
from .profile import MODELS, NAMES, profile, source
from .report import comparison
from .runtime import assets, host, serve

ERRORS = (
    ValueError,
    TypeError,
    KeyError,
    IndexError,
    OSError,
    ImportError,
    subprocess.SubprocessError,
    http.client.HTTPException,
)


def run_one(root, folder, model, revision):
    if (folder / "complete.json").exists():
        return ledger.verify(folder, model, revision)
    manifest = assets(model)
    before = host()
    need(
        before["free_ram"] >= 4 * 2**30 and before["free_mib"] >= 18000 and before["disk_free"] > 2**30,
        "insufficient host headroom",
    )
    traces = root / "local" / folder.name
    traces.mkdir(parents=True, exist_ok=True)
    tag = str(time.time_ns())
    ledger.write(traces / (tag + "-before.json"), ledger.blob({"host": before, "manifest": manifest}))
    try:
        with serve(traces, model) as client:
            spec = profile(model, client.inventory(before))
            ledger.write(traces / (tag + "-profile.json"), ledger.blob(spec))

            def guard():
                sample = host()
                if sample["free_ram"] < 2 * 2**30 or sample["free_mib"] < 128:
                    time.sleep(2)
                    sample = host()
                    need(
                        sample["free_ram"] >= 2 * 2**30 and sample["free_mib"] >= 128, "memory pressure"
                    )

            # A prompt-free cold load is separate from the per-message timeout.
            guard()
            load = client.preload(spec)
            ledger.write(traces / (tag + "-load.json"), ledger.blob(load))
            ledger.capture(folder, spec, client, revision, guard, preload=load)
            need(
                client.inventory(before) == spec["inventory"] and revision == source(),
                "runtime or source drift",
            )
    finally:
        try:
            after = released(before)
        except ERRORS as exc:
            raise ReleaseError("unconfirmed GPU release, no further loading") from exc
        ledger.write(traces / (tag + "-after.json"), ledger.blob(after))
    ledger.finalize(folder, model, revision)
    return ledger.verify(folder, model, revision)


class ReleaseError(RuntimeError):
    """A subsequent model must not be loaded."""


def released(before):
    for _ in range(30):
        after = host()
        if after["free_mib"] >= before["free_mib"] - 1024:
            return after
        time.sleep(1)
    raise ValueError("unconfirmed GPU release")


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("command", choices=["plan", "run", "verify"])
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--only", choices=NAMES)
    args = ap.parse_args(argv)
    if args.live != (args.command == "run"):
        ap.error("only run requires --live")
    root = args.out.resolve()
    try:
        need(not root.is_relative_to(ROOT), "use an external output directory")
        revision = source()
        data = ledger.blob(panel.plan())
        if args.command == "verify":
            need((root / "design.json").read_bytes() == data, "design drift")
        else:
            root.mkdir(parents=True, exist_ok=True)
            ledger.freeze(root / "design.json", data)
        if args.command == "plan":
            print("PASS 208 messages per model, no inference")
            return 0
        summaries = {}
        for name, model in zip(NAMES, MODELS, strict=True):
            if args.only and args.only != name:
                continue
            folder = root / name
            try:
                if args.live:
                    summaries[name] = run_one(root, folder, model, revision)
                else:
                    summaries[name] = ledger.verify(folder, model, revision)
                print("PASS", name)
            except ReleaseError as exc:
                print("BLOCKED", name, str(exc), file=sys.stderr)
                return 1
            except ERRORS as exc:
                print("INCOMPLETE", name, str(exc), file=sys.stderr)
        if args.only:
            return int(args.only not in summaries)
        if len(summaries) != 2:
            return 1
        report = comparison(summaries)
        if args.live:
            ledger.freeze(root / "comparison.md", report.encode())
        else:
            need((root / "comparison.md").read_bytes() == report.encode(), "comparison drift")
        print("PASS paired comparison")
        return 0
    except ERRORS as exc:
        print("FAIL", exc, file=sys.stderr)
        return 1

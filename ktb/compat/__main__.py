"""Reproduce the finite compatibility experiment with an independent plan."""

import argparse
import sys
from pathlib import Path

from .design import plan
from .schema import line
from .study import run, verify


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="action", required=True)
    make = commands.add_parser("plan", allow_abbrev=False)
    make.add_argument("design", type=Path)
    make.add_argument("--seed", type=int, required=True)
    make.add_argument("--question-seed", type=int, required=True)
    make.add_argument("--blocks", type=int, required=True)
    make.add_argument("--window", choices=("early", "late"), default="early")
    for action in ("run", "verify"):
        command = commands.add_parser(action, allow_abbrev=False)
        command.add_argument("design", type=Path)
        command.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.action == "plan":
        config = plan(args.seed, args.question_seed, args.blocks, args.window)
        with args.design.open("xb") as f:
            f.write(line(config))
        return
    job = run if args.action == "run" else verify
    result = job(args.design, args.output)
    for cell in result["matrix"]:
        if cell["cohort"] == "generated" and cell["target"] == "exact":
            print(cell["arm"], cell["family"], f"{cell['correct']}/{cell['n']}",
                  "ceiling", cell["ceiling"])
    print("PASS", args.action, len(result["matrix"]), "cells")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, RecursionError, OSError) as exc:
        # Keep raw facts, paths and local credentials out of diagnostics.
        reason = str(exc)
        if reason in {"changed cases.jsonl", "changed trials.jsonl", "changed summary.json"}:
            sys.exit("FAIL " + reason)
        sys.exit("FAIL invalid inputs, trial or output")

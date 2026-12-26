"""Generate, evaluate or verify public offline context contrasts."""

import argparse
import subprocess
import sys
from pathlib import Path

from ktb.direct.panel import need
from ktb.direct.profile import source
from ktb.represent.cli import ROOT

from .build import diversity
from .run import PROTOCOL, execute


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("generate", "evaluate", "verify"))
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--other-seed", type=int)
    parser.add_argument("--other-out", type=Path)
    args = parser.parse_args()
    runs = [(args.out, args.seed)]
    if args.other_seed is not None or args.other_out is not None:
        if args.command != "verify" or args.other_seed is None or args.other_out is None:
            parser.error("use both --other-seed and --other-out with verify")
        if args.seed == args.other_seed:
            parser.error("expected different seeds")
        runs.append((args.other_out, args.other_seed))
    try:
        revision = source()
        need(revision["dependencies"] == {"msgpack": "1.2.4", "portable-memory": "0.5.0"},
             "install the pinned representation dependencies")
        cases = []
        for root, seed in runs:
            need(not root.resolve().is_relative_to(ROOT), "use an external output directory")
            cases.extend(execute(args.command, root, seed, revision)["cases"])
        diversity(cases, len(runs))
        need(revision == source(), "source drift")
        print("PASS", PROTOCOL, args.command, len(cases), "distinct pairs")
    except (ValueError, KeyError, TypeError, IndexError, OSError, subprocess.SubprocessError) as exc:
        print("FAIL", exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

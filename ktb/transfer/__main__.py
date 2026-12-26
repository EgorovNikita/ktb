"""Generate a synthetic design, run it offline or independently replay the saved result."""

import argparse
import subprocess
import sys
from pathlib import Path

from . import PROTOCOL
from .experiment import plan
from .run import execute, generate


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    generate_parser = commands.add_parser("generate", allow_abbrev=False)
    generate_parser.add_argument("folder", type=Path)
    for name in ("seed", "question-seed", "groups"):
        generate_parser.add_argument("--" + name, type=int, required=True)
    generate_parser.add_argument("--smoke", action="store_true", help="seven regression histories only")
    run = commands.add_parser("run", allow_abbrev=False)
    run.add_argument("folder", type=Path)
    run.add_argument("output", type=Path)
    commands.add_parser("verify", allow_abbrev=False).add_argument("folder", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "generate":
            generate(args.folder, plan(args.seed, args.question_seed, args.groups, args.smoke))
        elif args.command == "run":
            execute(args.folder, args.output)
        else:
            execute(args.folder)
    except ValueError as exc:
        print("Rejected", str(exc), file=sys.stderr)
        return 1
    except (OSError, KeyError, TypeError, RecursionError, subprocess.SubprocessError):
        print("Rejected invalid input or unavailable runtime", file=sys.stderr)
        return 1
    print("PASS", PROTOCOL, args.command)
    return 0


if __name__ == "__main__":
    sys.exit(main())

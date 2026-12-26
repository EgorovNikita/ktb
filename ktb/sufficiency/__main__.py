"""Generate and run, verify a saved experiment, or read one complete message."""

import argparse
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("read")
    for command in ("run", "verify"):
        commands.add_parser(command).add_argument("folder", type=Path)
    args = parser.parse_args()
    if args.command == "read":
        from .reader import read

        sys.stdout.buffer.write(read(sys.stdin.buffer.read().decode()).encode())
        return

    from ktb.direct.panel import need
    from ktb.direct.profile import source
    from ktb.represent.cli import ROOT

    from .run import execute

    need(not args.folder.resolve().is_relative_to(ROOT), "use an external directory")
    before = source()
    need(
        before["dependencies"] == {"msgpack": "1.2.4", "portable-memory": "0.5.0"},
        "install pinned dependencies",
    )
    summary = execute(args.command, args.folder)
    need(before == source(), "checkout drift")
    print("PASS", summary["protocol"], args.command, before, len(summary["matrix"]), "cells")


if __name__ == "__main__":
    main()

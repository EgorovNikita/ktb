"""Reopen a single historical question after a late cancellation."""

import argparse
import subprocess
import sys

from ktb.compat.schema import line, loads

from . import Session


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--deny", action="store_true")
    parser.add_argument("--budget", type=int, default=1024)
    args = parser.parse_args()
    if args.worker:
        data = loads(sys.stdin.buffer.read())
        result = Session("index", args.budget).read(**data)
        sys.stdout.buffer.write(line({k: result[k] for k in ("mode", "answer", "missing", "bytes")}))
        return
    cards = [dict(rev=1, goal="ship", stage="approved", owner="lee",
                  source="approval-71", since=1, seen=1)]
    for now in (3, 6):
        query = dict(actor="lee", read=not args.deny, act=True, now=now, until=10,
                     hidden=[], journal={}, as_of=3, known_at=now)
        data = dict(cards=cards, query=query, restart=now == 6)
        cmd = [sys.executable, "-B", "-m", "ktb.continuation", "--worker",
               "--budget", str(args.budget)]
        sys.stdout.buffer.write(subprocess.check_output(cmd, input=line(data)))
        if now == 3:
            cards.append(dict(cards[0], rev=2, stage="cancelled", seen=5,
                              since=2, source="withdrawal-83"))


if __name__ == "__main__":
    main()

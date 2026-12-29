"""Try two reads of one day before and after a delayed execution report."""

import argparse
import json

from .engine import METHODS, MODES, trial


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", type=int, default=2)
    parser.add_argument("--known-at", type=int, help="default: show both 3 and 6")
    parser.add_argument("--actor", default="alex")
    parser.add_argument("--deny", action="store_true", help="withdraw read access")
    parser.add_argument("--no-act", action="store_true", help="withdraw permission to act")
    parser.add_argument("--journal", choices=["pending", "done"])
    parser.add_argument("--method", choices=METHODS, default="target")
    parser.add_argument("--mode", choices=MODES, default="cold")
    parser.add_argument("--budget", type=int, default=4096, help="reader input bytes")
    parser.add_argument("--trace", action="store_true", help="include wire frames and cost counters")
    args = parser.parse_args()
    cards = [
        dict(rev=1, stage="approved", goal="ship", owner="alex", source="approval", since=1, seen=1),
        dict(rev=2, stage="executed", goal="ship", owner="alex", source="receipt", since=2, seen=5),
    ]
    for tick in (3, 6) if args.known_at is None else (args.known_at,):
        q = dict(actor=args.actor, read=not args.deny, act=not args.no_act, as_of=args.as_of,
                 known_at=tick, journal={"ship": args.journal} if args.journal else {})
        try:
            result = trial(cards, q, args.method, args.budget, args.mode)
        except ValueError as exc:
            parser.error(str(exc))
        if not args.trace:
            result = {k: result[k] for k in ("answer", "missing", "bytes", "requests")}
        print(json.dumps(dict(as_of=args.as_of, known_at=tick, **result)))


if __name__ == "__main__":
    main()

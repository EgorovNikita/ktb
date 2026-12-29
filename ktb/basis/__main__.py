"""Check a test and a synthetic review across two disposable local commits."""

import argparse
import sys

from ktb.basis.demo import replay
from ktb.compat.schema import line


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--pim", action="store_true", help="compare a fresh PIM process at each step")
    args = cli.parse_args()
    for row in replay(args.pim):
        sys.stdout.buffer.write(line(row))


if __name__ == "__main__":
    main()

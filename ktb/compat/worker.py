"""Isolated endpoints. Read exactly one new request before returning a response."""

import sys
from pathlib import Path


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from ktb.compat.decision import answer, prepare
    from ktb.compat.schema import line, loads, require

    role, = sys.argv[1:]
    require(sys.flags.isolated and sys.dont_write_bytecode and role in ("gate", "answer"))
    require(not {"ktb.compat.design", "ktb.compat.oracle", "ktb.compat.score"} & sys.modules.keys())
    if role == "gate":
        from ktb.compat.wire import decode
    history = None
    for raw in sys.stdin.buffer:
        op, item = loads(raw)
        if role == "answer":
            require(op == "read")
            reply = answer(item)
        elif op == "receive":
            history = decode([frame.encode() for frame in item])
            reply = history
        else:
            require(op == "prepare" and history is not None)
            reply = prepare(history, item)
        sys.stdout.buffer.write(line(reply))
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, TypeError, RecursionError, OSError):
        sys.exit("invalid request")

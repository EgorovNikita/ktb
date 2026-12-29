"""JSONL trusted holder. Keep case labels and answer keys outside this process."""

import sys
from time import perf_counter_ns

from ktb.compat.schema import line, loads

from . import Session


def run(source, sink):
    session = None
    for raw in source:
        message = loads(raw)
        if type(message) is not dict:
            raise ValueError("invalid message")
        if message.keys() == {"method", "budget"}:
            session = Session(**message)
            continue
        if session is None or message.keys() != {"cards", "query", "restart"}:
            raise ValueError("invalid message")
        start = perf_counter_ns()
        result = session.read(**message)
        result["ns"] = perf_counter_ns() - start
        sink.write(line(result))
        sink.flush()


if __name__ == "__main__":
    run(sys.stdin.buffer, sys.stdout.buffer)

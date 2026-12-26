"""Version compatibility under two time cuts and a fresh local policy."""

from .decision import answer, decide, prepare
from .schema import CHAIN, GRAPH, loads, validate, validate_batch

__all__ = ["CHAIN", "GRAPH", "answer", "audit", "decide", "loads", "prepare", "validate", "validate_batch"]


def audit(history, query, row):
    """Import the independent verifier only on the evaluation path."""
    from .oracle import audit as check

    check(history, query, row)

"""Batch intake for portable dependency histories. No local policy is persisted."""

from ktb.compat import CHAIN, answer, loads, prepare, validate_batch
from ktb.compat.schema import require

MAX_BYTES = 16 * 1024 * 1024


def solve(facts_bytes, queries_bytes, strict=True):
    """Validate both complete inputs before returning any result.

    Both callers use depbridge/1.0.0 on the wire. The existing portable
    validator and support selector already enforce the strict chain, numeric
    and waiver rules, so we apply them for both values of the profile flag.
    Checking file identity and any canonical transport framing belongs to
    the caller with the trusted registry.
    """
    try:
        require(type(strict) is bool)
        for raw in (facts_bytes, queries_bytes):
            require(type(raw) is bytes and 0 < len(raw) <= MAX_BYTES)
        history, queries = loads(facts_bytes), loads(queries_bytes)
        validate_batch(history, queries)
        require(history["protocol"] == CHAIN)
        return [answer(prepare(history, q)) for q in queries]
    except (ValueError, RecursionError):
        raise ValueError("invalid_input") from None

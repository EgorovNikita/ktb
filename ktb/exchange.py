"""Common transformations for the two local exchange profiles."""

from datetime import datetime, timezone

STAMP = "2026-12-23T00:00:00Z"


def instant(day=None):
    return datetime.fromisoformat(day + "T00:00:00Z" if day else STAMP)


def calendar(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if value.tzinfo is None:
        raise ValueError("timezone missing")
    return value.astimezone(timezone.utc).date().isoformat()


def principal(actor):
    return {"owner": "human", "manager": "human", "assistant": "agent", "probe": "system"}.get(actor)


def views():
    return {mode: {"events": [], "documents": []} for mode in ("native", "agreed")}

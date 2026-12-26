"""Domain types and validation of one restored history."""

import json
from dataclasses import dataclass
from datetime import date

Scalar = str | int | float | bool


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def day(value, context):
    try:
        result = date.fromisoformat(value)
        if result.isoformat() != value:
            raise ValueError
        return result
    except (ValueError, TypeError) as exc:
        raise ValueError(f"{context}: invalid date {value!r}") from exc


@dataclass(frozen=True)
class Interval:
    effective: date
    until: date | None

    def active(self, when):
        return self.effective <= when and (self.until is None or when < self.until)


@dataclass(frozen=True)
class Claim:
    subject: str
    attribute: str
    value: Scalar
    scope: dict


@dataclass(frozen=True)
class Links:
    sources: tuple[str, ...]
    replaces: str | None
    target: str | None


@dataclass(frozen=True)
class Event:
    key: str
    actor: str | None
    kind: str
    claim: Claim
    interval: Interval
    recorded: date
    links: Links
    reason: str | None

    @classmethod
    def parse(cls, row, *, observation=False):
        key, kind = row["key"], row["kind"]
        start = day(row["effective"], key + ".effective")
        end = day(row["until"], key + ".until") if "until" in row else None
        if end is not None and end <= start:
            raise ValueError(f"{key}: invalid interval")
        if kind not in {"fact", "choice", "option", "check", "rule"}:
            raise ValueError(f"{key}: invalid kind")
        value = row["value"]
        if not isinstance(value, Scalar) or (kind in ("rule", "check") and type(value) is not bool):
            raise ValueError(f"{key}: invalid typed value")
        scope = row.get("qualifiers", {})
        if not isinstance(scope, dict) or not isinstance(row["sources"], list):
            raise TypeError(f"{key}: invalid scope or sources")
        identifiers = [key, row["subject"], row["attribute"], *row["sources"]]
        if not observation or "actor" in row:
            identifiers.append(row["actor"])
        identifiers.extend(row[k] for k in ("target", "replaces") if k in row)
        if not all(isinstance(x, str) and x for x in identifiers):
            raise ValueError(f"{key}: invalid identifier")
        return cls(
            key,
            row.get("actor"),
            kind,
            Claim(row["subject"], row["attribute"], value, scope),
            Interval(start, end),
            day(row["recorded"], key + ".recorded"),
            Links(tuple(row["sources"]), row.get("replaces"), row.get("target")),
            row.get("reason"),
        )


@dataclass(frozen=True)
class Document:
    key: str
    text: str


def unique(rows):
    by_key = {}
    for row in rows:
        key = row["key"]
        if canonical(by_key.setdefault(key, row)) != canonical(row):
            raise ValueError(f"collision: {key}")
    return by_key


def check_replacements(events):
    done = set()
    for key in events:
        path = {}
        while key in events and key not in done:
            if key in path:
                raise ValueError("cycle: " + " -> ".join([*path, key]))
            path[key] = None
            key = events[key].links.replaces
        done.update(path)


@dataclass(frozen=True)
class History:
    events: dict[str, Event]
    documents: dict[str, Document]

    @classmethod
    def parse(cls, public):
        events = {k: Event.parse(v) for k, v in unique(public["events"]).items()}
        docs = {k: Document(**v) for k, v in unique(public["documents"]).items()}
        for doc in docs.values():
            if not isinstance(doc.text, str) or not isinstance(doc.key, str) or not doc.key:
                raise ValueError("invalid document")
        check_replacements(events)
        return cls(events, docs)


@dataclass(frozen=True)
class Answer:
    status: str
    value: Scalar | None = None
    sources: tuple[str, ...] = ()
    events: tuple[str, ...] = ()
    detail: str = ""


@dataclass(frozen=True)
class Action:
    positive: str
    negative: str
    fallback: str = "check"

    def decide(self, state):
        if state.status == "known" and isinstance(state.value, bool):
            return self.positive if state.value else self.negative
        return self.fallback


ACTIONS = {"release": Action("close", "check"), "handover": Action("issue", "deny")}

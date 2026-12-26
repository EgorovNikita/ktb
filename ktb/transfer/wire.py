"""Trusted transport. Only the receiver can see restored histories or paid dictionaries."""

from copy import deepcopy
from datetime import date

from ktb.direct.panel import ARMS, WIDTHS, need
from ktb.direct.score import decode
from ktb.model import canonical
from ktb.necessity.wire import aliases, rename
from ktb.represent.formats import CODECS, LIMIT

from . import PROTOCOL, reader
from .domain import check_history, check_request

RULES = {
    "full": "Dates intact.",
    "drop": "Root recorded is null. Use March 9, 2025.",
    "cut10": "Root recorded means by March 10, 2025. Use day 9 if true, 11 otherwise.",
    "cut10_11": "Root recorded is 0 through March 10, 2025, 1 on day 11, 2 later. Use 9,11,12.",
    "drop_early": "Older checks with the same target and scope removed. Use remaining data.",
    "drop_latest": "Unique highest ranked check removed. Use remaining data.",
}
REGISTRATION = ("drop", "cut10", "cut10_11")
DICTIONARY = "\nDictionary\n"


def root(events):
    return next(i for i, e in enumerate(events) if e["kind"] == "choice" and "replaces" not in e)


def rank(e):
    return e["effective"], e["recorded"]


def suppress(history, projection):
    checks = [e for e in history["events"] if e["kind"] == "check"]
    if not checks:
        return history
    if projection == "drop_latest":
        highest = max(map(rank, checks))
        removed = [e for e in checks if rank(e) == highest]
        if len(removed) != 1:
            return history
    else:
        removed = [
            e for e in checks if any(
                other["target"] == e["target"] and other.get("qualifiers") == e.get("qualifiers")
                and rank(other) > rank(e) for other in checks
            )
        ]
    return dict(history, events=[e for e in history["events"] if e not in removed])


def slot(payload, index, arm):
    if arm == "direct":
        return payload["events"][index], "recorded"
    return payload[3][index], 7


def render(history, arm, projection, width):
    """Render a retained tree. Observation removal is applied separately, exactly once."""
    names = aliases(history, width)
    visible = rename(history, names) if width == "short" else history
    codec = CODECS[arm]
    payload = decode(codec.encode(visible))
    if projection in REGISTRATION:
        i = root(visible["events"])
        stamp = visible["events"][i]["recorded"]
        row, key = slot(payload, i, arm)
        row[key] = {
            "drop": None,
            "cut10": stamp <= "2025-03-10",
            "cut10_11": int(stamp > "2025-03-10") + int(stamp > "2025-03-11"),
        }[projection]
    header = f"{PROTOCOL} {arm} {projection} {width}\n{codec.legend}\n{RULES[projection]}"
    if width == "short":
        header += "\nPay the final alias-to-native dictionary once. Restore references by key."
    text = header + "\nHistory\n" + canonical(payload)
    if width == "short":
        text += DICTIONARY + canonical({alias: key for key, alias in names.items()})
    return text


def encode(history, arm="direct", projection="full", width="original"):
    need(arm in ARMS and width in WIDTHS and projection in RULES, "unsupported treatment")
    check_history(history)
    if projection in ("drop_early", "drop_latest"):
        history = suppress(history, projection)
    return render(history, arm, projection, width)


def inflate(payload, arm, projection):
    if arm == "direct":
        i = root(payload["events"])
    else:
        i = next(
            i for i, row in enumerate(payload[3])
            if payload[1][row[4]] == "choice" and "replaces" not in row[-1]
        )
    row, key = slot(payload, i, arm)
    value = row[key]
    if projection == "drop" and value is None:
        day = 9
    elif projection == "cut10" and type(value) is bool:
        day = 9 if value else 11
    elif projection == "cut10_11" and type(value) is int and value in (0, 1, 2):
        day = (9, 11, 12)[value]
    else:
        raise ValueError("invalid root code")
    stamp = date(2025, 3, day)
    row[key] = stamp.isoformat() if arm == "direct" else (stamp - date.fromisoformat(payload[0])).days


def unpack(text):
    need(type(text) is str and len(text.encode()) <= 4 * LIMIT, "invalid transfer")
    version, arm, projection, width = text.partition("\n")[0].split()
    need(version == PROTOCOL and arm in ARMS and width in WIDTHS and projection in RULES,
         "unsupported transfer")
    _, body = text.split("\nHistory\n")
    raw, _, dictionary = body.partition(DICTIONARY)
    payload = decode(raw)
    if projection in REGISTRATION:
        inflate(payload, arm, projection)
    visible = CODECS[arm].decode(canonical(payload).encode())
    check_history(visible)
    if width == "short":
        inverse = decode(dictionary)
        need(type(inverse) is dict and all(isinstance(v, str) and v for v in inverse.values())
             and len(set(inverse.values())) == len(inverse), "invalid alias dictionary")
        history = rename(visible, inverse)
        check_history(history)
    else:
        inverse = aliases(visible, "original")
        history = visible
    need(text == render(history, arm, projection, width), "noncanonical transfer")
    return visible, history, inverse, projection


def request(query, task):
    need(task in ("memory", "release"), "unknown task")
    return canonical({"protocol": PROTOCOL, "query": query, "task": task})


def normalize(raw, inverse):
    result = deepcopy(raw)
    release = result["release"]
    if release is not None:
        for field in ("events", "sources"):
            release[field] = sorted(inverse[k] for k in release[field])
    memory = result["memory"]
    for field in ("decision", "decision_source", "evidence", "evidence_source"):
        if memory[field] is not None:
            memory[field] = inverse[memory[field]]
    records = memory["trace"]["records"]
    memory["trace"]["records"] = [inverse[k] for k in records]
    return result


class Receiver:
    """Trusted side only. Cache syntax, never policy or answers."""

    def __init__(self, transfer):
        try:
            visible, self.history, self.inverse, self.projection = unpack(transfer)
        except (ValueError, KeyError, TypeError, IndexError, AttributeError,
                OverflowError, StopIteration, RecursionError):
            raise ValueError("invalid transfer") from None
        self.events = visible["events"]
        self.names = {e["key"]: self.events[i]["key"] for i, e in enumerate(self.history["events"])}

    def respond(self, frame, local):
        message = decode(frame)
        query, task = message["query"], message["task"]
        need(request(query, task) == frame, "invalid request frame")
        check_request(query, local)
        hidden = local["hidden"]
        if self.projection not in ("drop_early", "drop_latest"):
            need(set(hidden) <= self.names.keys(), "unknown policy key")
        blocked = {self.names[k] for k in hidden if k in self.names}
        # A dropped key remains a restriction, even when it cannot be cited.
        if task == "release":
            need(local["reviewed"] and not hidden, "release not available")
            return reader.release(self.events, query)
        return reader.memory(self.events, query, local["reviewed"], blocked)

    def evaluate(self, query, local):
        """Return raw and normalized replies for the trusted evaluator only."""
        check_request(query, local)
        allowed = local["reviewed"] and not local["hidden"]
        raw = {
            "release": self.respond(request(query, "release"), local) if allowed else None,
            "memory": self.respond(request(query, "memory"), local),
        }
        return raw, normalize(raw, self.inverse)

    def read(self, query, local):
        return self.evaluate(query, local)[1]


def restore(transfer):
    return Receiver(transfer).history


def read(transfer, query, local):
    return Receiver(transfer).read(query, local)

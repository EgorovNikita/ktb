"""Fixed symbolic receiver. No access to evaluator modules or identifiers."""

import json
import sys
from dataclasses import asdict

from . import partial, reader
from .exchange import calendar
from .model import Answer, Event, History, canonical, check_replacements


def interpret(kind, value):
    if kind in ("rule", "check") and type(value) is str and value in ("true", "false"):
        return value == "true"
    return value


def decode(objects, policy):
    """Project actual accepted native records, without consulting the sender."""
    events, docs = [], []
    predecessors = {}
    for key, obj in objects.items():
        native = obj["native"]
        if native["id"] != key:
            raise ValueError("ID drift")
        if "supersededBy" in native:
            predecessors[native["supersededBy"]] = key.removeprefix("fact_")
    for key, obj in objects.items():
        n = obj["native"]
        if key.startswith("ep_"):
            docs.append({"key": key[3:], "text": n["details"]})
            continue
        extra = obj["ext"]["ktb"]
        value = json.loads(n["object"]) if extra.get("jsonScalar") else n["object"]
        if policy == "bool_by_role":
            value = interpret(extra.get("kind"), value)
        row = {
            "key": key.removeprefix("fact_"),
            "subject": n["subject"],
            "attribute": n["predicate"],
            "value": value,
            "effective": calendar(n["tValidFrom"]),
            "recorded": calendar(n["createdAt"]),
            "sources": [n["episodeID"].removeprefix("ep_")],
        }
        if n.get("assertedBy"):
            row["actor"] = n["assertedBy"].partition(":")[2]
        row.update({k: extra[k] for k in ("kind", "qualifiers", "reason", "actor") if k in extra})
        if "target" in extra:
            target = extra["target"]
            row["target"] = target.removeprefix("fact_") if isinstance(target, str) else None
        if key in predecessors:
            row["replaces"] = predecessors[key]
        successor = objects.get(n.get("supersededBy"), {}).get("native", {})
        if n.get("tValidTo") and not (
            extra.get("derivedEnd") and n["tValidTo"] == successor.get("tValidFrom")
        ):
            row["until"] = calendar(n["tValidTo"])
        events.append(row)
    return {"events": events, "documents": docs}


def legacy_scope(rows, query, history, usable):
    role = {"handover": "rule", "release": "check", "verified": "check"}.get(query["op"])
    if not role:
        return []
    choices = {
        e.key for e in reader.applicable(history, query) if e.kind == "choice" and not e.claim.scope
    }
    problems = []
    for row in rows:
        if row.get("kind") != role or isinstance(row.get("qualifiers"), dict):
            continue
        # The missing field could have matched exactly. A visible unrelated
        # coordinate or a future registration can still rule this row out.
        possible = {**row, "qualifiers": query.get("qualifiers", {})}
        if partial.uncertain(possible, query, choices, usable=usable):
            problems.append(row["key"] + ": missing qualifiers")
    return problems


def predict(view, query, safe=False, *, legacy=False):
    strict = safe and not legacy
    usable, missing, rejected = partial.partition(view["events"], strict_scope=strict)
    events = {k: Event.parse(r, observation=True) for k, r in usable.items()}
    check_replacements(events)
    history = History(events, {})
    if safe and legacy:
        risks = legacy_scope(view["events"], query, history, usable)
        if risks:
            return Answer("abstain", detail=", ".join(risks))
    problem = partial.unsupported(view["events"], query["op"])
    if problem and not strict:
        return Answer("unsupported", detail=problem)
    if missing:
        active = reader.applicable(history, query)
        choices = {e.key for e in active if e.kind == "choice" and not e.claim.scope}
        latest = max(
            (
                (e.interval.effective.isoformat(), e.recorded.isoformat())
                for e in active
                if e.kind == "check"
                and e.links.target in choices
                and canonical(e.claim.scope) == canonical(query.get("qualifiers", {}))
            ),
            default=None,
        )
        risks = [
            f"{k}: {rejected[k]}"
            for k, row in missing.items()
            if partial.uncertain(
                partial.objection(row, strict),
                query,
                choices,
                latest,
                usable,
                missing.values() if strict else None,
            )
        ]
        if risks:
            return Answer("abstain" if strict else "unknown", detail="uncertain: " + ", ".join(risks))
    if problem:
        return Answer("unsupported", detail=problem)
    return reader.answer(history, query)


def respond(policy, frame):
    request = json.loads(frame)
    if policy == "constant":
        answer = Answer("known", "check")
    elif policy == "query_only":
        answer = (
            Answer("known", "check")
            if request["query"]["op"] in ("handover", "release")
            else Answer("unknown")
        )
    else:
        answer = predict(
            decode(request["objects"], policy),
            request["query"],
            policy in ("safe", "legacy_safe"),
            legacy=policy == "legacy_safe",
        )
    return canonical(asdict(answer)).encode()


def main(policy):
    def restrict(event, args):
        if event == "open" or event.startswith(
            ("os.", "socket.", "subprocess.", "ctypes.", "winreg.", "import")
        ):
            raise PermissionError("Receiver capability denied")

    limited = None
    if policy == "sparse":
        from .sparse_reader import predict as limited
    if policy in ("latest_scoped", "native_rank"):
        from .rank_reader import predict as limited

    sys.addaudithook(restrict)
    frame = sys.stdin.buffer.read()
    sys.stdout.buffer.write(limited(frame) if limited else respond(policy, frame))

"""Distinguish readable assertions, uncertain objections and proof eligibility."""

from .model import Event, canonical, day, unique


def valid_id(value):
    return isinstance(value, str) and bool(value.strip())


def scope_required(row):
    # Unknown roles may still represent decisions.
    return row.get("kind") not in ("option", "fact")


def partition(rows, *, strict_scope=False):
    usable, incomplete, notes = {}, {}, {}
    for key, row in unique(rows).items():
        try:
            if strict_scope and scope_required(row) and not isinstance(row.get("qualifiers"), dict):
                raise ValueError("missing or malformed qualifiers")
            for name in ("subject", "attribute", "target", "replaces"):
                if name in row and not valid_id(row[name]):
                    raise ValueError(f"invalid {name}")
            if strict_scope and scope_required(row):
                if not valid_id(row.get("actor")):
                    raise ValueError("missing actor")
            Event.parse(row, observation=True)
            if row["kind"] == "check" and not row.get("target"):
                raise KeyError("target")
        except (ValueError, TypeError, KeyError) as exc:
            notes[key] = f"{type(exc).__name__}: {exc}"
            incomplete[key] = row
        else:
            usable[key] = row
            if "actor" not in row:
                notes[key] = "missing actor, observation only"
    return usable, incomplete, notes


def objection(row, strict):
    # None is an unknown coordinate for risk analysis only. It never enters History.
    if strict and "qualifiers" not in row:
        return dict(row, qualifiers=None)
    return row


def replacement_risk(row, q, usable):
    """OMP resolves the reference ID, origin, type and pinned revision before this point.

    Retirement survives expiration and check ordering. Only an applicable old
    assertion can affect this query. An ambiguous successor cannot prove a grant.
    """
    ref = row.get("replaces")
    old = usable.get(ref) if valid_id(ref) else None
    if not old or ref == row["key"]:
        return False
    if any(valid_id(row.get(k)) and row[k] != old[k] for k in ("subject", "attribute")):
        return False
    if row.get("kind") in ("choice", "fact", "rule", "check", "option") and row["kind"] != old["kind"]:
        return False
    scope = row.get("qualifiers")
    if isinstance(scope, dict) and canonical(scope) != canonical(old.get("qualifiers", {})):
        return False
    for field, cutoff in (("recorded", "known_at"), ("effective", "as_of")):
        try:
            if day(row[field], field).isoformat() > q[cutoff]:
                return False
        except (KeyError, ValueError):
            pass
    return True


def certainly_retired(row, q, usable):
    """Cover the only material scope completion with an independently visible edge."""
    kind = row.get("kind")
    if kind not in ("choice", "rule", "check"):
        return False
    scope = {} if kind == "choice" and q["op"] in ("verified", "release") else q.get("qualifiers", {})
    return any(
        e.get("replaces") == row["key"]
        and e["kind"] == kind
        and e["subject"] == q["subject"]
        and e["attribute"] == q["attribute"]
        and e["effective"] <= q["as_of"]
        and e["recorded"] <= q["known_at"]
        and canonical(e.get("qualifiers")) == canonical(scope)
        for e in usable.values()
    )


def redundant_choice(row, q, choices, usable, incomplete):
    # A second assertion of the same selection contributes no evidence to a
    # targeted verification unless a check can point to it. Check all records,
    # including damaged ones, before concluding that it has no incoming edge.
    if q["op"] not in ("release", "verified") or row.get("kind") != "choice" or not choices:
        return False
    if "value" not in row or any(
        canonical(usable[k]["value"]) != canonical(row["value"]) for k in choices
    ):
        return False
    for other in (*usable.values(), *incomplete):
        if other.get("kind") in ("choice", "fact", "rule", "option"):
            continue
        if not valid_id(other.get("target")) or other["target"] == row["key"]:
            return False
    return True


def uncertain(row, q, choices, latest=None, usable=None, strict_rows=None):
    """False requires an independently known exclusion, not an absent coordinate."""
    if usable and replacement_risk(row, q, usable):
        # Inspect the predecessor, not the successor's own end or precedence.
        old = usable[row["replaces"]]
        if uncertain(old, q, choices, latest):
            return True
    if any(valid_id(row.get(k)) and row[k] != q[k] for k in ("subject", "attribute")):
        return False
    roles = {
        "handover": {"rule"},
        "release": {"choice", "check"},
        "verified": {"choice", "check"},
        "reason": {"choice"},
        "current": {"choice", "rule", "fact"},
    }.get(q["op"], set())
    kind = row.get("kind")
    if not valid_id(kind) or kind not in {"choice", "rule", "check", "fact", "option"}:
        kind = None
    if kind is not None and kind not in roles:
        return False
    for field in ("effective", "recorded", "until"):
        if field not in row:
            continue
        try:
            day(row[field], field)
        except ValueError:
            continue
        if field == "until" and row[field] <= q["as_of"]:
            return False
        if field != "until" and row[field] > q["known_at" if field == "recorded" else "as_of"]:
            return False
    scope = row.get("qualifiers", {})
    scopes = [q.get("qualifiers", {})]
    if "check" in roles and kind in ("choice", None):
        scopes = [{}] if kind == "choice" else [{}, *scopes]
    if isinstance(scope, dict) and all(canonical(scope) != canonical(s) for s in scopes):
        return False
    if strict_rows is not None and not isinstance(scope, dict):
        if certainly_retired(row, q, usable) or redundant_choice(row, q, choices, usable, strict_rows):
            return False
    if kind == "check":
        if valid_id(row.get("target")) and row["target"] not in choices:
            return False
        if latest:
            try:
                clock = tuple(day(row[f], f).isoformat() for f in ("effective", "recorded"))
                if clock < latest:
                    return False
            except (ValueError, KeyError):
                pass
    return True


def unsupported(rows, op):
    if rows and all("kind" not in e for e in rows):
        return "event role vocabulary unavailable"
    role = {"release": "check", "verified": "check", "handover": "rule"}.get(op)
    if role:
        relevant = [e for e in rows if e.get("kind") == role]
        if relevant and not any(type(e.get("value")) is bool for e in relevant):
            return f"no typed boolean {role} values"
        if role == "check" and relevant and not any(e.get("target") for e in relevant):
            return "no check targets"
    return None

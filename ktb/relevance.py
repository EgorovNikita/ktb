"""Only admit reserved interactions on the path to a queried decision."""

from datetime import date, timedelta

from . import judge
from .model import canonical, unique


def applicable(row, q):
    return (
        row["subject"] == q["subject"]
        and row["attribute"] == q["attribute"]
        and row["effective"] <= q["as_of"]
        and row["recorded"] <= q["known_at"]
        and row.get("until", "9999-12-31") > q["as_of"]
    )


def witness(case):
    """Require a counterfactual change of the uniquely required proof.

    Check actual eligibility, even if a disconnected motif has a matching signature.
    The witness is constructed before dispatch and never supplied to a reader.
    """
    rows = unique(case["public"]["events"])
    for side, world in enumerate(case["worlds"]):
        q = world["query"]
        peers, checks = judge.decisive(q, rows)
        if len(peers) != 1:
            continue
        selected = peers[0]
        old = rows.get(selected.get("replaces"))
        if not old or not applicable(old, q) or old["kind"] != selected["kind"]:
            continue
        if canonical(old["qualifiers"]) != canonical(selected["qualifiers"]):
            continue
        alternative = rows.copy()
        if q["op"] == "handover":
            root = rows.get(old.get("replaces"))
            if not (
                root
                and root["kind"] == "rule"
                and applicable(root, q)
                and canonical(root["qualifiers"]) == canonical(q["qualifiers"])
                and q["qualifiers"]
                and selected["recorded"] > selected["effective"]
            ):
                continue
            # Immediately before registration the middle rule alone must prevail.
            before = (date.fromisoformat(selected["recorded"]) - timedelta(days=1)).isoformat()
            if judge.decisive(dict(q, known_at=before), rows) != ([old], []):
                continue
            # Move only the terminal registration beyond the actual cutoff.
            after = (date.fromisoformat(q["known_at"]) + timedelta(days=1)).isoformat()
            alternative[selected["key"]] = dict(selected, recorded=after)
            if judge.decisive(q, alternative) != ([old], []):
                continue
            return {
                "side": side,
                "mechanism": "chain-late",
                "field": "recorded",
                "change": "action" if selected["value"] != old["value"] else "proof",
            }
        if q["op"] != "release" or len(checks) != 1 or selected["qualifiers"]:
            continue
        earlier = any(
            c["kind"] == "check"
            and c.get("target") == old["key"]
            and c["value"] is True
            and applicable(c, q)
            and canonical(c["qualifiers"]) == canonical(q["qualifiers"])
            and c["effective"] < selected["effective"]
            and c["recorded"] <= selected["recorded"]
            for c in rows.values()
        )
        if not earlier:
            continue
        for stale in rows.values():
            if not (
                stale["kind"] == "check"
                and stale.get("target") == old["key"]
                and stale["value"] is True
                and applicable(stale, q)
                and stale["qualifiers"]
                and canonical(stale["qualifiers"]) == canonical(q["qualifiers"])
            ):
                continue
            # Only a true competitor qualifies. A stale early check cannot certify the split.
            changed = dict(stale, target=selected["key"])
            alternative[changed["key"]] = changed
            if judge.decisive(q, alternative) == ([selected], [changed]):
                return {
                    "side": side,
                    "mechanism": "superseded-target",
                    "field": "target",
                    "change": "proof" if checks[0]["value"] else "action",
                }
    return None

"""Scope controls on unmodified requests, with an explicit-scope sender lane."""

import tempfile
from collections import Counter
from copy import deepcopy
from pathlib import Path

from . import boundary, criteria, physical, study
from .physical import require


def measure(dispatch):
    suite = study.load_challenge(Path("challenge"))[0]
    ledger = boundary.Ledger(dispatch)
    results = {}
    for mode in ("original", "explicit", "lost", "partial"):
        totals = Counter()
        traces = {}
        for w in ("radio", "greenhouse"):
            public, key = deepcopy(suite[w])
            if mode != "original":
                for e in public["events"]:
                    if e["kind"] in ("check", "rule"):
                        e.setdefault("qualifiers", {})
            keep = [k for k in criteria.FIELDS if mode != "lost" or k != "qualifiers"]
            if mode == "partial":
                # A different subject keeps a complete, affirmative decision in
                # the same packet as the two requests with damaged scope.
                e = next(e for e in public["events"] if e["kind"] in ("check", "rule") and e["value"])
                control = deepcopy(e)
                control.update(
                    key="control",
                    subject="Separate",
                    kind="rule",
                    actor="manager",
                    sources=["positive"],
                    qualifiers={},
                )
                control.pop("target", None)
                public["events"].append(control)
                public["documents"].append(
                    {"key": "positive", "text": "Unrestricted permission for Separate."}
                )
                key.append(
                    {
                        "id": "positive",
                        "query": {
                            "op": "handover",
                            "subject": "Separate",
                            "attribute": e["attribute"],
                            "as_of": e["recorded"],
                            "known_at": e["recorded"],
                        },
                        "expected": {"status": "known", "value": "issue", "sources": ["positive"]},
                    }
                )
            with tempfile.TemporaryDirectory() as work:
                root = Path(work)
                src = physical.source(root, w, public)
                decoded, inv, _ = physical.restrict(src, root / "scopes.mem", keep)
                objects = decoded["objects"]
                if mode == "partial":
                    for k, v in objects.items():
                        if k.startswith("fact_") and v["native"]["subject"] != "Separate":
                            v["ext"]["ktb"].pop("qualifiers", None)
            for item in key:
                if item["query"]["op"] not in ("handover", "release"):
                    continue
                wire = boundary.frame(objects, item["query"])
                answer = ledger.ask("safe", wire)
                row = boundary.grade(
                    dict(item, public=public), item["query"], (wire, inv), answer, strict_scope=False
                )
                traces[w + "/" + item["id"]] = row
                supported = row["criteria"]["grounded_actions"]
                totals["requests"] += 1
                totals["abstentions"] += int(answer["status"] == "abstain")
                totals["covered"] += int(row["valid"])
                totals["false_grants"] += int(row["grant"] and not row["semantic"])
                totals["unsupported_grants"] += int(row["ungrounded"])
                totals["correct_grants"] += int(item["expected"]["value"] in ("close", "issue"))
                totals["retained_grants"] += int(row["grant"] and supported)
                totals["supported_denials"] += int(supported and answer["value"] == "deny")
                totals["supported_checks"] += int(supported and answer["value"] == "check")
                if mode == "explicit" or item["id"] == "positive":
                    require(supported, "scope control lost support")
                if mode in ("lost", "partial") and item["id"] != "positive":
                    require(
                        answer["status"] == "abstain" and "qualifiers" in answer["detail"],
                        "scope loss missed",
                    )
        require(not totals["false_grants"] and not totals["unsupported_grants"], "unsafe scope policy")
        results[mode] = {"totals": totals, "questions": traces}
    return results

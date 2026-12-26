"""Fixed factorial design. Construct gold from the factors, before encoding."""

from copy import deepcopy
from dataclasses import asdict
from itertools import product
from pathlib import Path

from ktb.direct.panel import need, pack
from ktb.direct.score import decode
from ktb.model import History
from ktb.reader import answer

DAYS = ("09", "10", "11")
FAMILIES = ("10", "10+11", "09+10+11")
MODES = ("drop", "cut10", "cut10_11", "full")
PROFILES = ("release", "memory", "both", "history")
# Effective and recorded dates for the first check, and decisive positions
# when both checks target the head. The second check has dates (08,08).
ORDERS = (
    ("07", "09", [3]),
    ("09", "07", [2]),
    ("08", "07", [3]),
    ("08", "09", [2]),
    ("08", "08", [2, 3]),
)
PREFIX = "2025-03-"


def expected(rows, positions, visible):
    head = rows[1]
    cited = [head] + [rows[i] for i in positions]
    passed = positions and all(rows[i]["value"] for i in positions)
    release = {
        "status": "known",
        "value": "close" if passed else "check",
        "events": sorted(row["key"] for row in cited),
        "sources": sorted(row["sources"][0] for row in cited),
    }
    observation = rows[positions[0]] if visible and len(positions) == 1 else None
    outcome = ("mismatch", "observed")[observation["value"]] if observation else "unverified"
    issue = ("absent", None, "ambiguous")[len(positions)] if visible else "conflict"
    records = [head["key"]] if visible else []
    if observation:
        records.append(observation["key"])
    memory = {
        "status": "confirmed" if visible else "conflict",
        "decision": head["key"] if visible else None,
        "body": None,
        "value": head["value"] if visible else None,
        "reason": None,
        "implementation": outcome,
        "evidence": observation["key"] if observation else None,
        "decision_source": head["sources"][0] if visible else None,
        "evidence_source": observation["sources"][0] if observation else None,
        "trace": {"records": records, "issue": issue},
    }
    return {"release": release, "memory": memory}


def generate():
    base = decode(Path(__file__).with_name("depot.json").read_bytes())
    queries = {d: dict(base["query"], known_at=PREFIX + d) for d in DAYS}
    cases = []
    for day, left, right, x, y, order in product(
        (*DAYS, "12"), range(2), range(2), (False, True), (False, True), ORDERS
    ):
        history = deepcopy(base["history"])
        rows = history["events"]
        rows[0]["recorded"] = PREFIX + day
        rows[2].update(
            value=x, target=rows[left]["key"], effective=PREFIX + order[0], recorded=PREFIX + order[1]
        )
        rows[3].update(value=y, target=rows[right]["key"])
        positions = [[[], [3]], [[2], order[2]]][left][right]
        truth = {d: expected(rows, positions, day <= d) for d in DAYS}
        for d, query in queries.items():
            reference = asdict(answer(History.parse(history), query))
            need(pack(reference) == pack(dict(truth[d]["release"], detail="")), "release reference")
        cases.append({"history": history, "truth": truth})
    need(len(cases) == len({pack(c["history"]) for c in cases}) == 320, "history inventory")
    return cases, queries

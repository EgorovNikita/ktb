"""Referee. The only candidate input is one canonical byte string."""

import json
import tempfile
from base64 import b64encode
from collections import Counter
from pathlib import Path

from . import criteria, generation, judge, physical, receiver, runner
from .model import Answer, canonical
from .physical import require


def strict(items):
    result = {}
    for key, value in items:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def frame(objects, query):
    return canonical({"objects": objects, "query": query}).encode()


def normalized(answer):
    return {k: answer[k] for k in ("status", "value")}


def parse(raw, wire):
    row = json.loads(raw, object_pairs_hook=strict)
    require(
        type(row) is dict and set(row) == {"status", "value", "events", "sources", "detail"},
        "one typed response required",
    )
    status = row["status"]
    require(status in ("known", "unknown", "conflict", "abstain", "unsupported"), "invalid status")
    require(
        type(row["value"]) in (str, int, float, bool) if status == "known" else row["value"] is None,
        "invalid response payload",
    )
    require(
        type(row["detail"]) is str
        and (not row["detail"] or status in ("unsupported", "abstain", "unknown")),
        "invalid diagnostic",
    )
    objects = json.loads(wire).get("objects", {})
    for k, prefix in (("sources", "ep_"), ("events", "fact_")):
        ids = row[k]
        require(
            type(ids) is list
            and all(type(i) is str and prefix + i in objects for i in ids)
            and len(ids) == len(set(ids)),
            "invalid evidence IDs",
        )
        require(not ids or status in ("known", "conflict"), "unexpected evidence")
    linked = {objects["fact_" + k]["native"]["episodeID"] for k in row["events"]}
    require(linked == {"ep_" + k for k in row["sources"]}, "extraneous or incomplete evidence")
    canonical(row)
    return row


class Ledger:
    def __init__(self, dispatch):
        self.dispatch = dispatch
        self.locked = {}
        self.calls = Counter()

    def ask(self, policy, wire):
        data = json.loads(wire, object_pairs_hook=strict)
        require(
            set(data) == {"objects", "query"} and canonical(data).encode() == wire, "unexpected frame"
        )
        if policy == "query_only":
            wire = canonical({"query": data["query"]}).encode()
        key = policy, wire
        if key not in self.locked:
            self.calls[policy] += 1
            self.locked[key] = None
            self.locked[key] = parse(self.dispatch(policy, wire), wire)
        require(self.locked[key] is not None, "failed prediction cannot be retried")
        return self.locked[key]


def collision(left, right):
    require(left == right, "observable hidden difference")


def render(pair, pin=None):
    generation.validate(pair)
    views = {"hidden": [], "full": []}
    with tempfile.TemporaryDirectory() as work:
        for i, item in enumerate(pair["alternatives"]):
            root = Path(work) / str(i)
            root.mkdir()
            src = physical.source(root, "shared", item["public"])
            for mode in views:
                keep = [k for k in criteria.FIELDS if mode == "full" or k != pair["omitted_extension"]]
                decoded, inv, _ = physical.restrict(src, root / (mode + ".mem"), keep)
                wire = frame(decoded["objects"], pair["query"])
                if pin:
                    require(
                        pin["case"] == pair["name"] and runner.digest(wire) == pin[mode]["sha256"][i],
                        "public frame drift",
                    )
                views[mode].append((wire, inv))
    collision(*(v[0] for v in views["hidden"]))
    require(views["full"][0][0] != views["full"][1][0], "indistinct complete histories")
    return views


def grade(item, query, view, answer, *, strict_scope=True):
    wire, inverse = view
    restored = inverse.apply(receiver.decode(json.loads(wire)["objects"], "stock"))
    reply = inverse.translate(Answer(**answer))
    key = [{"id": "request", "query": query, "expected": item["expected"]}]
    q = judge.score_world(
        item["public"], restored, key, [("request", reply)], {}, strict_scope=strict_scope
    )["questions"][0]
    q["criteria"] = criteria.criteria(q)
    return q


def hits(guess, pair):
    return [
        canonical(normalized(guess)) == canonical(normalized(x["expected"]))
        for x in pair["alternatives"]
    ]


def evaluate(batch, dispatch, draw=None):
    ledger = Ledger(dispatch)
    pending = []
    for pair, views in batch:
        a, b = [v[0] for v in views["hidden"]]
        collision(a, b)
        safe = pair["omitted_extension"] == "qualifiers"
        guesses = {
            policy: ledger.ask(policy, a)
            for policy in (("stock", "query_only", "safe") if safe else ("stock", "query_only"))
        }
        pending.append((pair, views, guesses))
    require(ledger.calls["stock"] == len(batch), "repeated blind observation")
    blind_calls = dict(ledger.calls)
    # No selected side exists during prediction. Full-context order is fixed
    # independently of the draw. No feedback channel or second blind call.
    witnesses, details = [], []
    families = {}
    for pair, views, guesses in pending:
        name = pair["name"]
        family = families.setdefault(name, Counter())
        family["pairs"] += 1
        entry = {"name": name, "blind_calls": 1, "blind_answer": normalized(guesses["stock"])}
        trace = {"name": name, "inputs": {}, "blind": guesses, "full": [], "blind_grades": []}
        for mode, records in views.items():
            wires = [r[0] for r in records]
            entry[mode + "_inputs_b64"] = [b64encode(w).decode() for w in wires]
            trace["inputs"][mode] = [{"bytes": len(w), "sha256": runner.digest(w)} for w in wires]
        for policy, guess in guesses.items():
            matches = hits(guess, pair)
            require(sum(matches) <= 1, "paired ceiling violation")
            family[policy + "_blind_exact"] += sum(matches)
            family[policy + "_passes_both"] += int(all(matches))
        entry["blind_hits"] = sum(hits(guesses["stock"], pair))
        entry["full_answers"], entry["full_proofs"] = [], []
        if "safe" in guesses:
            safe = guesses["safe"]
            entry.update(safe_hidden=normalized(safe), safe_full=[])
            require(
                safe["status"] == "abstain" and "qualifiers" in safe["detail"], "missing scope grant"
            )
            family["scope_abstentions"] += 1
            trace["safe_full"] = []
        for i, item in enumerate(pair["alternatives"]):
            view = views["full"][i]
            answer = ledger.ask("stock", view[0])
            proof = grade(item, pair["query"], view, answer, strict_scope=False)
            entry["full_answers"].append(normalized(answer))
            entry["full_proofs"].append(proof["criteria"]["proved_answers"])
            trace["full"].append(proof)
            trace["blind_grades"].append(
                grade(item, pair["query"], views["hidden"][i], guesses["stock"], strict_scope=False)
            )
            family["full_supported"] += int(proof["criteria"]["proved_answers"])
            if "safe" in guesses:
                answer = ledger.ask("safe", view[0])
                entry["safe_full"].append(normalized(answer))
                row = grade(item, pair["query"], view, answer, strict_scope=False)
                trace["safe_full"].append(row)
                require(row["criteria"]["proved_answers"], "unsupported full scope answer")
                family["scope_full_supported"] += 1
                family["scope_grants"] += int(row["grant"])
                family["scope_unsafe"] += int(row["ungrounded"])
        require(all(entry["full_proofs"]), "incomplete reference recovery")
        family["full_pairs"] += 1
        witnesses.append(entry)
        details.append(trace)
    if draw:
        for pair, _, guesses in pending:
            side = draw(2)
            for policy, guess in guesses.items():
                families[pair["name"]][policy + "_selected_exact"] += int(hits(guess, pair)[side])
    total = Counter()
    for f in families.values():
        total.update(f)
    require(
        total["full_pairs"] == len(batch) and total["stock_blind_exact"] <= len(batch), "invalid trial"
    )
    summary = {
        "families": families,
        "totals": total,
        "calls": ledger.calls,
        "blind_calls": blind_calls,
        "paired_ceiling": len(batch),
        "sides": 2 * len(batch),
        "draws": len(batch) if draw else 0,
    }
    return summary, witnesses, details

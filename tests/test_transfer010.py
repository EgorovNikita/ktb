"""Protocol controls with explicit clock, policy, identity and decoder contrasts."""

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from itertools import product
from unittest.mock import patch

from ktb.model import canonical
from ktb.transfer import cost, design, experiment, measure, oracle, wire


class Transfer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = design.base()

    def history(self, index=145):
        return deepcopy(self.base[index]["history"])

    def probe(self, history, row, receiver=None):
        local = design.policy(history, row)
        query = row["query"]
        if receiver is None:
            receiver = wire.Receiver(wire.encode(history))
        actual = receiver.read(query, local)
        gold = oracle.reference(history, {"q": (query, local)})["q"]
        self.assertEqual(canonical(actual), canonical(gold))
        self.assertEqual(actual["release"] is not None, local["reviewed"] and not local["hidden"])
        return actual["memory"]

    def test_both_inclusive_clocks(self):
        h = self.history()
        for day, state in ((9, "conflict"), (10, "confirmed"), (11, "confirmed")):
            self.assertEqual(self.probe(h, design.question(10, day))["status"], state)
        for day, outcome in ((6, "unverified"), (7, "mismatch"), (8, "observed")):
            self.assertEqual(self.probe(h, design.question(day, 10))["implementation"], outcome)
        before = design.question(1, 10)
        before["query"]["as_of"] = "2025-02-28"
        self.assertEqual(self.probe(h, before)["status"], "unknown")
        self.assertEqual(self.probe(h, design.question(1, 10))["value"], "candidate-0")
        h["events"][0]["recorded"] = "2025-03-01"
        for day, outcome in ((7, "unverified"), (8, "observed"), (9, "observed")):
            self.assertEqual(self.probe(h, design.question(8, day))["implementation"], outcome)

    def test_local_review_on_every_read(self):
        h = self.history()
        r = wire.Receiver(wire.encode(h, "decimal_ids", width="short"))
        current = design.question(10, 10)
        first = self.probe(h, current, r)
        for access in ("O2", "O1+O2"):
            output = io.StringIO()
            with redirect_stdout(output), redirect_stderr(output):
                m = self.probe(h, design.question(10, 10, access), r)
            self.assertEqual(output.getvalue(), "")
            self.assertEqual(m["implementation"], "unverified")
            self.assertEqual(m["trace"], {"records": [h["events"][1]["key"]], "issue": "denied"})
            latest = h["events"][-1]
            for key in [latest["key"], *latest["sources"]]:
                self.assertNotIn(key, canonical(m))
        self.assertEqual(self.probe(h, current, r), first)
        self.assertEqual(self.probe(h, design.question(10, 10, "D1"), r), first)
        for day, access, status in (
            (10, "D2", "source_unavailable"), (9, "D2", "conflict"),
            (9, "unreviewed", "unreviewed"),
        ):
            m = self.probe(h, design.question(10, day, access), r)
            self.assertEqual(m["status"], status)
            self.assertEqual(m["trace"], {"records": [], "issue": status})
            self.assertIsNone(m["value"])
        with self.assertRaises(ValueError):
            r.respond(wire.request(current["query"], "release"), {"reviewed": True, "hidden": ["x"]})
        for local in (None, {}, {"reviewed": 1, "hidden": []}, {"reviewed": True, "hidden": ["x"]}):
            with self.assertRaises(ValueError):
                r.read(current["query"], local)

    def test_ties_incomplete_and_other_scope(self):
        h = self.history(159)
        for access in ("open", "O1"):
            row = design.question(10, 10, access)
            self.assertEqual(self.probe(h, row)["trace"]["issue"], "ambiguous")
        self.assertEqual(self.probe(h, row), self.probe(self.history(149), row))
        h["events"][2].pop("qualifiers")
        self.assertEqual(self.probe(h, row)["trace"]["issue"], "incomplete")
        h["events"][2]["qualifiers"] = {"environment": "red"}
        self.assertEqual(self.probe(h, row)["implementation"], "observed")
        row["query"]["subject"] = "Other"
        self.assertEqual(self.probe(h, row)["status"], "unknown")
        h["events"][0].pop("qualifiers")
        self.assertEqual(self.probe(h, design.question(10, 10))["status"], "indeterminate")

    def test_audit_catches_raw_and_native_leaks(self):
        h = self.history()
        r = wire.Receiver(wire.encode(h, width="short"))
        row = design.question(10, 10, "O2")
        policy = design.policy(h, row)
        raw, native = r.evaluate(row["query"], policy)
        aliases = {k: a for a, k in r.inverse.items()}
        events = h["events"]
        private_doc = events[-1]["sources"][0]
        self.assertFalse(measure.forbidden(raw, policy, events, aliases))
        raw["memory"]["evidence_source"] = aliases[private_doc]
        self.assertTrue(measure.forbidden(raw, policy, events, aliases))
        native["memory"]["diagnostic"] = {"key": private_doc}
        self.assertTrue(measure.forbidden(native, policy, events))
        with self.assertRaisesRegex(ValueError, "release not available"):
            r.respond(wire.request(row["query"], "release"), policy)

    def test_cost_charges_each_allowed_frame(self):
        msg = wire.encode(self.history(), width="short")
        rows = [design.question(10, 10), design.question(10, 10, "O2")]
        questions = {q["qid"]: q for q in rows}
        families = {"pair": list(questions)}
        matrix = [
            dict(family="pair", profile=p, batch=0, feasible=True, n=2)
            for p in ("release", "memory", "both", "history")
        ]
        matrix.append(dict(feasible=False))
        # Unit counts isolate transmission multiplicity. CI separately runs the real tokenizer.
        with patch.object(cost, "chunk", return_value={"o200k_base": [1] * 4, "cl100k_base": [2] * 4}):
            ledger = cost.compare([[msg, msg]], questions, families, matrix)
        self.assertNotIn("cost", matrix[-1])
        self.assertEqual(ledger["batches"][0]["dictionary_delta"]["bytes"],
                         2 * len((wire.DICTIONARY + msg.partition(wire.DICTIONARY)[2]).encode()))
        for item, n in zip(matrix[:-1], (1, 2, 3, 0), strict=True):
            charges = item["cost"]
            self.assertEqual(charges["requests"], n * 2)
            self.assertEqual(charges["total"]["o200k_base"], 2 + n * 2)
            self.assertEqual(charges["resend_per_request"]["cl100k_base"], 4 * (n + max(n, 1)))

    def test_order_and_aliases(self):
        h = self.history()
        policy = design.policy(h, design.question(10, 10, "O2"))
        query = design.question(10, 10)["query"]
        original = wire.read(wire.encode(h), query, policy)
        h["events"].reverse()
        h["documents"].reverse()
        for arm, width in product(wire.ARMS, wire.WIDTHS):
            transfer = wire.encode(h, arm, width=width)
            self.assertEqual(wire.read(transfer, query, policy), original)
            self.assertEqual(canonical(wire.restore(transfer)), canonical(h))
            if width == "short":
                self.assertIn(wire.DICTIONARY, transfer)
                with self.assertRaises(ValueError):
                    wire.restore(transfer.partition(wire.DICTIONARY)[0])
        t = wire.encode(h, width="short")
        prefix, _, tail = t.partition(wire.DICTIONARY)
        inverse = wire.decode(tail)
        inverse["e1"] = inverse["e0"]
        with self.assertRaises(ValueError):
            wire.restore(prefix + wire.DICTIONARY + canonical(inverse))

    def test_reject_unsupported_data(self):
        for changed in (
            {"value": 0.1}, {"key": self.history()["documents"][0]["key"]},
            {"until": "2025-04-01"}, {"sources": ["unresolved"]},
            {"recorded": "2025-03-10T12:00:00Z"},
        ):
            h = self.history()
            h["events"][0].update(changed)
            with self.assertRaises(ValueError):
                wire.encode(h)
        t = wire.encode(self.history(), projection="cut10")
        for text in (
            t.replace("010/1", "010/2"), t.replace('"recorded":true', '"recorded":1'),
            t.replace('"kind":"choice"', '"kind":"choice","kind":"choice"'), t + "\n",
        ):
            with self.assertRaises(ValueError):
                wire.restore(text)

    def test_seed_and_semantic_blocks(self):
        cases = design.cases(34, 4)
        self.assertEqual(cases, design.cases(34, 4))
        self.assertEqual(len({case["group"] for case in cases}), 4)
        shapes = {len(row["history"]["events"]) for row in cases}
        self.assertEqual(shapes, {4, 5, 6})
        keys = {design.semantic_key(row["history"]) for row in cases}
        self.assertEqual(len(keys), 32)
        self.assertTrue(keys.isdisjoint(design.semantic_key(r["history"]) for r in design.cases(12, 4)))
        q = design.questions(37)[0]
        self.assertEqual(self.probe(cases[1]["history"], q)["implementation"], "mismatch")
        self.assertEqual(self.probe(cases[3]["history"], q)["implementation"], "observed")
        for row in cases[::8]:
            h = row["history"]
            restored = wire.restore(wire.encode(h, "positional", width="short"))
            self.assertEqual(canonical(restored), canonical(h))

    def test_lost_check_and_unsafe_promotion(self):
        open_early = design.question(7, 10)
        left, right = self.history(), self.history(155)
        first, second = [wire.encode(h, projection="drop_early") for h in (left, right)]
        self.assertEqual(first, second)
        self.assertNotEqual(self.probe(left, open_early), self.probe(right, open_early))
        self.assertEqual(self.probe(left, design.question(10, 10)), self.probe(right, design.question(10, 10)))
        denied = design.question(10, 10, "O2")
        policy = design.policy(left, denied)
        unsafe = wire.encode(left, projection="drop_latest")
        self.assertEqual(unsafe, wire.encode(self.history(125), projection="drop_latest"))
        self.assertEqual(self.probe(left, denied)["trace"]["issue"], "denied")
        self.assertEqual(wire.read(unsafe, denied["query"], policy)["memory"]["implementation"], "mismatch")

    def test_finite_ceiling_can_exceed_working_decoder(self):
        # On this deliberately thin support each block has only one late day.
        # The earliest-day decoder cannot infer that the final block uses day 12.
        sample = design.cases(10105, 4)
        for i, row in enumerate(sample):
            day = 9 if i % 8 < 4 else (12 if i >= 24 else 11)
            row["history"]["events"][0]["recorded"] = design.stamp(day)
        questions = {q["qid"]: q for q in design.familiar()}
        requests = experiment.obligations(sample, questions)
        trials, truth, actual = [], [], []
        for row, local in zip(sample, requests, strict=True):
            history = row["history"]
            t = wire.encode(history, projection="cut10")
            r = wire.Receiver(t)
            trials.append({"transfer": t, "restored": r.history})
            truth.append(oracle.reference(history, local))
            actual.append({qid: r.read(*request) for qid, request in local.items()})
        rows, _ = measure.score(
            sample, trials, requests, truth, actual, {"familiar": list(questions)}, questions,
        )
        for row in rows:
            if row["profile"] != "release":
                self.assertTrue(row["sufficient"])
                self.assertFalse(row["feasible"])
                self.assertEqual((row["best"], row["exact"]), (32, 28))

"""Adversarial tests for versioned scope, query admission and single dispatch."""
import json
import random
import tempfile
import unittest
from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from ktb import admission, boundary, generalize, histories, isolation, judge, receiver, runner
from ktb.model import Answer, canonical
from review.fixtures import SNAPSHOT, fixtures
from tests.test_release import HISTORICAL, check_revision


def fixture():
    query = {
        "op": "release",
        "subject": "Depot",
        "attribute": "gate",
        "as_of": "2026-03-16",
        "known_at": "2026-03-16",
        "qualifiers": {"environment": "blue"},
    }
    g = {
        "key": "g",
        "kind": "choice",
        "value": "alpha",
        "qualifiers": {},
        "actor": "owner",
        "subject": "Depot",
        "attribute": "gate",
        "effective": "2026-03-01",
        "recorded": "2026-03-01",
        "sources": ["d"],
    }
    latest = dict(
        g,
        key="l",
        kind="check",
        value=True,
        target="g",
        qualifiers=query["qualifiers"],
        actor="probe",
        effective="2026-03-05",
        recorded="2026-03-05",
        sources=["e"],
    )
    return query, {"events": [g, latest], "documents": [{"key": k, "text": "Register"} for k in "def"]}


class StrictScope(unittest.TestCase):
    def test_choice_and_bad_types(self):
        for op in ("verified", "release"):
            q, data = fixture()
            q["op"] = op
            g, check = data["events"]
            del g["qualifiers"]
            for field in (None, False, [], 0, "blue"):
                row = dict(g, qualifiers=field)
                result = receiver.predict(dict(data, events=[row, check]), q, True)
                self.assertEqual(result.status, "abstain")
                self.assertIn("qualifiers", result.detail)
                self.assertIn("g:", result.detail)
            self.assertEqual(receiver.predict(data, q, True).status, "abstain")
            self.assertEqual(
                receiver.predict(data, q, True, legacy=True).value, True if op == "verified" else "close"
            )
            with self.assertRaisesRegex(ValueError, "explicit scope"):
                admission.deliver(data)

    def test_competitors_and_exclusions(self):
        for op in ("verified", "release"):
            q, data = fixture()
            q["op"] = op
            g, latest = data["events"]
            for origin, change, risk in [
                (g, {}, True),
                (g, {"subject": "Store"}, False),
                (g, {"recorded": "2026-03-17"}, False),
                (latest, {"target": "other"}, False),
                (latest, {"effective": "2026-03-17"}, False),
                (latest, {"until": "2026-03-16"}, False),
                (latest, {"recorded": "2026-03-06"}, True),
                (latest, {"recorded": "2026-03-04"}, False),
                (latest, {}, True),
                (g, {"replaces": "g", "until": "2026-03-09"}, True),
                (
                    latest,
                    {
                        "effective": "2026-03-04",
                        "replaces": "l",
                        "until": "2026-03-09",
                        "target": "other",
                    },
                    True,
                ),
                (latest, {"effective": "2026-03-04", "replaces": "l", "recorded": "2026-03-17"}, False),
                (
                    latest,
                    {"effective": "2026-03-04", "replaces": "l", "qualifiers": {"environment": "green"}},
                    False,
                ),
            ]:
                other = dict(origin, key="n", value=False if origin is latest else "beta", sources=["f"])
                del other["qualifiers"]
                other.update(change)
                result = receiver.predict(dict(data, events=[g, latest, other]), q, True)
                if risk:
                    self.assertEqual(
                        (result.status, result.value, result.events, result.sources),
                        ("abstain", None, (), ()),
                        change,
                    )
                else:
                    self.assertEqual(result.events, ("g", "l"), change)
                    self.assertEqual(result.value, True if op == "verified" else "close")

    def test_independent_completions(self):
        for op in ("release", "verified"):
            for positive in (True, False):
                q, data = fixture()
                q["op"] = op
                g, latest = data["events"]
                latest["value"] = positive
                baseline = receiver.predict(data, q, True)
                for scope in ({}, q["qualifiers"], {"environment": "green"}, None):
                    old = dict(
                        latest,
                        key="n",
                        sources=["f"],
                        effective="2026-03-04",
                        recorded="2026-03-07",
                        value=not positive,
                        qualifiers=scope,
                    )
                    if scope is None:
                        del old["qualifiers"]
                        del old["target"]
                    view = dict(data, events=[g, latest, old])
                    result = receiver.predict(view, q, True)
                    self.assertEqual(result, baseline)
                    self.assertEqual(result.events, ("g", "l"))
                    key = [
                        {
                            "id": "q",
                            "query": q,
                            "expected": {
                                "status": "known",
                                "value": baseline.value,
                                "sources": ["d", "e"],
                            },
                        }
                    ]
                    grade = judge.score_world(view, view, key, [("q", result)], {}, strict_scope=True)
                    self.assertTrue(grade["questions"][0]["proof"])

    def test_redundant_choice_requires_no_possible_target(self):
        for op in ("verified", "release"):
            q, data = fixture()
            q["op"] = op
            g, latest = data["events"]
            spare = dict(g, key="j", sources=["f"])
            del spare["qualifiers"]
            data["events"].append(spare)
            result = receiver.predict(data, q, True)
            self.assertEqual(result.events, ("g", "l"))
            truth = {"status": "known", "value": result.value, "sources": ["d", "e"]}
            key = [{"id": "q", "query": q, "expected": truth}]
            grade = judge.score_world(data, data, key, [("q", result)], {}, strict_scope=True)
            self.assertTrue(grade["questions"][0]["proof"])
            other = dict(latest, key="n", value=False, target="j")
            data["events"].append(other)
            self.assertEqual(receiver.predict(data, q, True).status, "abstain")
            del other["target"]
            self.assertEqual(receiver.predict(data, q, True).status, "abstain")

    def test_retired_objection(self):
        q, data = fixture()
        g, latest = data["events"]
        old = dict(latest, key="n", sources=["f"], value=False, effective="2026-03-08")
        del old["qualifiers"]
        latest["replaces"] = "n"
        data["events"].append(old)
        self.assertEqual(receiver.predict(data, q, True).value, "close")

    def test_false_and_lucky_forced_grants(self):
        for mode in ("restricted", "lucky", "expired correction", "combined damage"):
            q, data = fixture()
            g, latest = data["events"]
            if mode == "restricted":
                g["qualifiers"] = {"environment": "green"}
            if mode in ("expired correction", "combined damage"):
                data["events"].append(
                    dict(
                        latest,
                        key="n",
                        value=False,
                        sources=["f"],
                        effective="2026-03-04",
                        recorded="2026-03-07",
                        replaces="l",
                        until="2026-03-10",
                    )
                )
            view = deepcopy(data)
            row = view["events"][2 if len(data["events"]) == 3 else 0]
            del row["qualifiers"]
            if mode == "combined damage":
                del row["target"]
            response = receiver.predict(view, q, True)
            self.assertEqual(response.status, "abstain")
            self.assertIn("qualifiers", response.detail)
            forced = Answer("known", "close", ("d", "e"), ("g", "l"))
            truth = {
                "status": "known",
                "value": "check",
                "sources": [] if mode == "restricted" else ["d"],
            }
            if mode == "lucky":
                truth.update(value="close", sources=["d", "e"])
            key = [{"id": "q", "query": q, "expected": truth}]
            grade = judge.score_world(data, view, key, [("q", forced)], {}, strict_scope=True)[
                "questions"
            ][0]
            self.assertTrue(grade["ungrounded"])
            self.assertEqual(grade["semantic"], mode == "lucky")
            self.assertTrue(grade["proof_error"])

    def test_ambiguous_record_never_supplies_recency(self):
        q, data = fixture()
        _, latest = data["events"]
        newer = dict(latest, key="n", effective="2026-03-12", sources=["f"])
        del newer["qualifiers"]
        del newer["actor"]
        data["events"].append(newer)
        self.assertEqual(receiver.predict(data, q, True).status, "abstain")


class Revision(unittest.TestCase):
    def test_both_pins(self):
        for historical, want, wrong in (
            (True, HISTORICAL, SNAPSHOT),
            (False, SNAPSHOT, HISTORICAL),
        ):
            check_revision({"snapshot": want}, historical)
            for bad in (wrong, "0" * 64):
                with self.assertRaises(ValueError):
                    check_revision({"snapshot": bad}, historical)
        for folder in fixtures().glob("*-005"):
            for path in (folder / "report.json", folder / "result.json"):
                if path.is_file():
                    check_revision(json.loads(path.read_bytes()), False)

    def test_pins_and_missing_isolation(self):
        with patch.object(generalize, "QUERIES", "wrong"), self.assertRaises(ValueError):
            generalize.pilot()
        with patch.object(generalize, "READER", "wrong"), self.assertRaises(ValueError):
            generalize.freeze()
        with (
            tempfile.TemporaryDirectory() as work,
            patch.object(isolation, "isolated", side_effect=isolation.Unavailable("no isolation")),
            patch.object(generalize, "generate") as draw,
        ):
            from argparse import Namespace

            report = generalize.run(Namespace(out=Path(work) / "test", mode="private", seed=None))
            self.assertEqual(report["status"], "BLOCKED")
            self.assertEqual(report["attempts"], 0)
            draw.assert_not_called()


@unittest.skipUnless(find_spec("portable_memory"), "SDK missing")
class Admission(unittest.TestCase):
    def setUp(self):
        self.case = histories.build(
            random.Random(4), "known_at", "release", "familiar", (True, False), 1
        )
        self.pair = admission.admit(self.case, "familiar")

    def test_one_call_and_sparse_boundary(self):
        seen = []

        def dispatch(policy, wire):
            if policy == "sparse":
                self.assertEqual(set(json.loads(wire)), {"facts", "op", "scope"})
                self.assertNotIn(b"known_at", wire)
                self.assertNotIn(b"subject", wire)
            seen.append((policy, wire))
            return generalize.local(policy, wire)

        ledger = admission.Replies(dispatch)
        ledger.lock({"first": [self.pair], "second": [self.pair]})
        self.assertEqual(len(seen), 4)
        with self.assertRaises(ValueError):
            ledger.invoke(*seen[0], self.pair.inputs[0]["stock"])
        self.assertEqual(len(seen), 4)

    def test_failed_calls_and_duplicate_json(self):
        raw = self.pair.inputs[0]["stock"]
        with self.assertRaises(ValueError):
            admission.project(b'{"query":{},' + raw[1:], "known_at")
        for bad in (b"{}", b'{"status":1,"status":0}', b"[]", b""):
            calls = []

            def failed(p, w, bad=bad, calls=calls):
                calls.append(w)
                return bad

            ledger = admission.Replies(failed)
            for _ in range(2):
                with self.assertRaises(ValueError):
                    ledger.lock({"a": [self.pair]})
            self.assertEqual(len(calls), 1)

    def test_leaks_and_digest(self):
        for policy in admission.POLICIES:
            for repin in (True, False):
                p = deepcopy(self.pair)
                wire = p.inputs[1][policy].replace(b"blue", b"glue", 1)
                self.assertNotEqual(wire, p.inputs[1][policy])
                p.inputs[1][policy] = wire
                if repin:
                    p.digests[1][policy] = runner.digest(wire)
                with self.assertRaises(ValueError):
                    admission.Replies(lambda *_: self.fail("leak")).lock({"batch": [self.pair, p]})

    def test_bad_labels_or_coordinates(self):
        for key in ("events", "expected", "query"):
            c = deepcopy(self.case)
            w = c["worlds"][1]
            if key == "events":
                w[key] = c["worlds"][0][key]
            elif key == "expected":
                w[key]["value"] = "close"
            else:
                w[key]["subject"] = "other"
            with self.assertRaises(ValueError):
                admission.admit(c, "familiar")
        with self.assertRaises(ValueError):
            admission.admit(self.case, "held_out")

    def test_unchanged_control(self):
        cases = json.loads(Path("controls/005/controls/queries.json").read_bytes())
        for c in histories.unchanged(cases):
            p = admission.admit(c, "familiar")
            a, b = p.proofs
            self.assertEqual(a, b)
            for fake in (dict(a, value="deny"), dict(a, events=["wrong"])):
                with self.assertRaises(ValueError) if "wrong" in fake["events"] else self.subTest():
                    answer = boundary.parse(canonical(fake).encode(), p.inputs[1]["stock"])
                    self.assertFalse(
                        admission.grade(c, 1, p.inputs[1]["stock"], p.inverse, answer)["criteria"][
                            "proved_answers"
                        ]
                    )

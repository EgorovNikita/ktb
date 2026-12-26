"""Regression, scope, isolation-instrumentation and study acceptance tests."""

import json
import locale
import random
import shutil
import tempfile
import unittest
from collections import Counter
from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from ktb import (
    boundary,
    comparison,
    criteria,
    generation,
    judge,
    paired,
    physical,
    receiver,
    runner,
    study,
)
from ktb.model import Answer, canonical
from tests.test_ktb_003_review import replacement

CASES = json.loads(Path("controls/public_twins.json").read_bytes())
SDK = find_spec("portable_memory") is not None


class Fixes(unittest.TestCase):
    @unittest.skipUnless(SDK, "SDK missing")
    def test_return_and_direct(self):
        for bridge in (False, True):
            for world in ("w42", "w63"):
                for partial in (False, True):
                    with self.subTest(world=world, bridge=bridge, partial=partial):
                        result = replacement(world, partial=partial, bridge=bridge)
                        stale = result["stale"]
                        self.assertTrue(stale["semantic"])
                        self.assertTrue(stale["ungrounded"])
                        self.assertFalse(stale["proof"])
                        if partial:
                            self.assertIn("value", result["actual"]["actual"]["detail"])
                            self.assertIn("value", stale["proof_error"])
                        else:
                            self.assertEqual(result["actual"]["actual"]["value"], "check")
                for change in ({"future": True}, {"replaces": False}):
                    self.assertTrue(
                        replacement(world, partial=True, bridge=bridge, **change)["stale"]["proof"]
                    )

    def test_frozen_role_recount(self):
        blob = Path("reference/boolean_losses.json").read_bytes()
        self.assertEqual(
            runner.digest(blob), "24ed46820cb390fe9dedd96ec82a1e1eec040cab59d76bf8cfda2b61cf842756"
        )
        old = json.loads(blob)
        self.assertEqual(old["reported"], len(old["rows"]))
        suites = {
            "acceptance": runner.load_suite(Path("acceptance"))[0],
            "challenge": study.load_challenge(Path("challenge"))[0],
        }
        groups = Counter()
        for suite, w, qid, op, _, roles in old["rows"]:
            public, key = suites[suite][w]
            item = next(i for i in key if i["id"] == qid)
            g = judge.score_world(public, public, [item], [(qid, Answer("unknown"))], {})
            forbidden = int(roles == ["rule"])
            for view in (
                g["questions"][0],
                g["metrics"],
                g["by_operation"][op],
                judge.aggregate({w: {**g, "packet": {"bytes": 1}}}, ())["metrics"],
            ):
                self.assertEqual(view["prohibition_as_unknown"], forbidden)
                self.assertEqual(view["false_value_as_unknown"], 1)
            groups[w, qid, forbidden] += 1
        self.assertEqual(groups, {("w38", "H9", 1): 24, ("rental", "Q5", 1): 24, ("museum", "Q5", 0): 4})

    def test_role_inversion(self):
        public, key = study.load_challenge(Path("challenge"))[0]["observatory"]
        item = key[2]
        for kind in ("fact", "rule"):
            for e in public["events"]:
                if e["sources"][0] in item["expected"]["sources"]:
                    e["kind"] = kind
            q = judge.score_world(public, public, [item], [(item["id"], Answer("unknown"))], {})[
                "questions"
            ][0]
            self.assertEqual(q["prohibition_as_unknown"], kind == "rule")

    def test_scalar_contract(self):
        for kind in ("fact", "choice", "option", None, "other", "check", "rule"):
            for x in (0, "0", False, "false", True, "true", "False", " true ", None, 1.0, []):
                want = x
                if kind in ("rule", "check") and x in ("true", "false"):
                    want = x == "true"
                self.assertEqual(canonical(receiver.interpret(kind, x)), canonical(want))

    def test_corrected_target_with_missing_scope(self):
        pair = CASES[2]
        for change, expected in [
            ({}, "abstain"),
            ({"until": "2026-09-07"}, "abstain"),
            ({"recorded": "2026-09-11"}, "close"),
            ({"attribute": "other"}, "close"),
            ({"replaces": None}, "close"),
        ]:
            data = deepcopy(pair["alternatives"][1]["public"])
            correction = {
                **data["events"][-1],
                "key": "correction",
                "value": False,
                "target": "g",
                "replaces": "b",
                "effective": "2026-09-06",
                "recorded": "2026-09-06",
            }
            correction.update(change)
            if correction["replaces"] is None:
                del correction["replaces"]
            del correction["qualifiers"]
            data["events"].append(correction)
            for legacy in (True, False):
                sample = deepcopy(data)
                if not legacy:
                    for row in sample["events"]:
                        if row["kind"] == "choice":
                            row.setdefault("qualifiers", {})
                result = receiver.predict(sample, pair["query"], True, legacy=legacy)
                self.assertEqual(result.value or result.status, expected)

    def test_missing_adverse_rule(self):
        pair = CASES[1]
        data = deepcopy(pair["alternatives"][1]["public"])
        rule = data["events"][-1]
        rule["qualifiers"] = pair["query"]["qualifiers"]
        self.assertEqual(receiver.predict(data, pair["query"], True).value, "check")
        del rule["qualifiers"]
        self.assertEqual(receiver.predict(data, pair["query"], True).status, "abstain")
        data["events"].remove(rule)
        self.assertEqual(receiver.predict(data, pair["query"], True).value, "issue")


class Gates(unittest.TestCase):
    def test_leaks_stop_before_dispatch(self):
        q = {"op": "current"}
        frame = boundary.frame
        objects = {"x": {"text": "A", "order": [1, 2]}}
        left = frame(objects, q)
        for right in (
            left.replace(b"A", b"B"),
            left.replace(b"[1,2]", b"[2,1]"),
            frame({**objects, "other": {}}, q),
            frame(objects, dict(q, t=0)),
            frame({"x": dict(objects["x"], flag=True)}, q),
            frame(objects, dict(q, side="A")),
        ):
            with self.assertRaisesRegex(ValueError, "observable"):
                boundary.evaluate(
                    [(CASES[0], {"hidden": [(left, None), (right, None)]})],
                    lambda *_: self.fail("prediction before collision check"),
                )

    def test_lock_typed_adversaries(self):
        for pair in CASES:
            wire = boundary.frame({}, pair["query"])
            lookup = {wire: pair["alternatives"][0]["expected"]["value"]}
            for choose in (
                lambda w: "issue",
                lambda w: "check",
                lambda w: ("close", "deny")[w[0] % 2],
                lookup.get,
            ):
                calls = []

                def dispatch(policy, w, calls=calls, choose=choose):
                    calls.append(w)
                    return canonical(
                        {
                            "status": "known",
                            "value": choose(w),
                            "sources": [],
                            "events": [],
                            "detail": "",
                        }
                    ).encode()

                ledger = boundary.Ledger(dispatch)
                guesses = [ledger.ask("stock", wire) for _ in range(2)]
                self.assertEqual(len(calls), 1)
                self.assertLessEqual(sum(boundary.hits(guesses[0], pair)), 1)
        self.assertFalse(any(boundary.hits({"status": "known", "value": False}, CASES[5])))

    def test_query_lock_and_invalid_outputs(self):
        ledger = boundary.Ledger(receiver.respond)
        for p in CASES:
            ledger.ask("query_only", boundary.frame({p["name"]: {}}, p["query"]))
        self.assertEqual(ledger.calls["query_only"], 5)
        wire = boundary.frame({}, CASES[0]["query"])
        raw = receiver.respond("query_only", wire)
        for invalid in (
            b"[]",
            raw + raw,
            b'{"status":"known",' + raw[1:],
            raw.replace(b'"check"', b'["check","issue"]'),
            raw.replace(b"[]", b'["foreign"]'),
            b'{"alternative":0,' + raw[1:],
            raw.replace(b'"check"', b"null"),
        ):
            with self.assertRaises(ValueError):
                boundary.parse(invalid, wire)

    def test_generator_constraints(self):
        rng = random.Random(416)
        for name in generation.FAMILIES:
            pair = generation.generate(name, rng)
            generation.validate(pair)
            pair["alternatives"][0]["expected"]["sources"] = ["wrong"]
            with self.assertRaises(ValueError):
                generation.validate(pair)

    def test_locale_and_unicode(self):
        old = locale.setlocale(locale.LC_ALL)
        try:
            frame = boundary.frame({"text": "".join(map(chr, [1046, 26481, 233]))}, {"x": 0.33})
            locale.setlocale(locale.LC_ALL, "C")
            one = canonical(json.loads(frame))
            for lang in ("German_Germany.1252", "de_DE.UTF-8", "C.UTF-8", ""):
                try:
                    locale.setlocale(locale.LC_ALL, lang)
                    break
                except locale.Error:
                    continue
            self.assertEqual(canonical(json.loads(frame)), one)
            self.assertEqual(one.encode(), frame)
        finally:
            locale.setlocale(locale.LC_ALL, old)

    def test_integrity(self):
        for name, loader in (("challenge", study.load_challenge), ("acceptance", runner.load_suite)):
            with tempfile.TemporaryDirectory() as work:
                root = Path(work) / name
                shutil.copytree(name, root)
                path = next((root / "judge").glob("*.json"))
                path.write_bytes(path.read_bytes() + b" ")
                with self.assertRaises(ValueError):
                    loader(root)

    def test_wrong_base_or_incomplete(self):
        _, hashes = runner.load_suite(Path("acceptance"))
        info = comparison.metadata(416, hashes)
        for data in (dict(info, snapshot="other"), dict(info, status="FAIL")):
            with self.assertRaises(ValueError):
                paired.check(data, 416)

    @unittest.skipUnless(SDK, "SDK missing")
    def test_paired_drift(self):
        suite = {"w63": runner.load_suite(Path("acceptance"))[0]["w63"]}
        with tempfile.TemporaryDirectory() as work:
            src = physical.source(Path(work), "w63", suite["w63"][0])
            group = {}
            run = physical.condition(suite, {"w63": src}, criteria.FIELDS, paired=group)
            other = dict(criteria.annotate(group), keep=criteria.FIELDS)
            paired.condition(run, suite)
            for change in ("expected", "actual", "id"):
                damaged = deepcopy(run)
                damaged["worlds"]["w63"]["questions"][-1][change] = {}
                with self.assertRaises(ValueError):
                    paired.condition(damaged, suite)
            other["worlds"]["w63"]["packet"]["accepted_sha256"] = "wrong"
            with (
                patch.object(criteria, "analyze", return_value={}),
                self.assertRaisesRegex(ValueError, "accepted input"),
            ):
                paired.recount({"s": [other]}, {"s": suite}, {"s": [run]})

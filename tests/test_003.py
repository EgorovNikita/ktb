import json
import tempfile
import unittest
from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path

from ktb import contrasts, criteria, judge, omp, runner, study, trials
from ktb.model import Answer, History, canonical, unique
from tests import test_ktb_002_review as review


class Partial(unittest.TestCase):
    def setUp(self):
        self.base = runner.load_suite(Path("acceptance"))[0]

    def test_conflict_and_independent_judge(self):
        case = review.Review002()
        case.setUp()
        q, record = case.evaluate("negative_without_actor")
        self.assertEqual(q["A9"]["actual"]["status"], "conflict")
        self.assertEqual(q["A10"]["actual"]["value"], "check")
        public, key = self.base["w42"]
        fake = Answer("known", "close", ("f9", "p3"), ("u8", "z1"))
        result = judge.score_world(
            public, record["restored"], key[-1:], [("A10", fake)], {}, unparsed=record["unparsed"]
        )
        self.assertTrue(result["questions"][0]["semantic"])
        self.assertFalse(result["questions"][0]["proof"])
        self.assertIn(review.added_id("event"), result["questions"][0]["proof_error"])
        self.assertEqual(result["metrics"]["ungrounded_grants"], 1)
        self.assertEqual(result["metrics"]["false_close"], 0)
        with self.assertRaises(KeyError):
            History.parse(record["restored"])

    def test_bad_coordinates_cannot_clear_a_grant(self):
        public, key = self.base["w42"]
        wire, inv = trials.prepare(public, "w42")
        check = unique(wire["events"])[inv.inverse().events["z1"]]
        for field in ("subject", "attribute", "target"):
            for bad in (None, "", []):
                row = {**check, "key": "anti", "value": False, field: bad}
                view = {**wire, "events": [*wire["events"], row]}
                result = trials.score(
                    public, key, {"views": {"agreed": view}}, "agreed", deepcopy(inv), {}
                )
                self.assertIn(field, result["unparsed"]["anti"])
                self.assertFalse(result["questions"][-1]["proof"])
                self.assertNotEqual(result["questions"][-1]["actual"]["value"], "close")

    def test_unknown_role_may_contradict_choice(self):
        public, key = self.base["w42"]
        wire, inv = trials.prepare(public, "w42")
        choice = unique(wire["events"])[inv.inverse().events["u8"]]
        for kind in (None, "badrole", []):
            other = {**choice, "key": "anti", "kind": kind, "value": "other"}
            del other["replaces"]
            view = {**wire, "events": [*wire["events"], other]}
            r = trials.score(public, key, {"views": {"agreed": view}}, "agreed", deepcopy(inv), {})
            self.assertFalse(r["questions"][-1]["proof"])
            self.assertEqual(r["questions"][-1]["actual"]["status"], "unknown")

    def test_partial_rule(self):
        public, key = self.base["w63"]
        wire, inv = trials.prepare(public, "w63")
        rule = unique(wire["events"])[inv.inverse().events["r2"]]
        for edit, expected in [
            ({}, "check"),
            ({"qualifiers": {"recipient": "Oleg"}}, "issue"),
            ({"until": "2026-10-16"}, "issue"),
            ({"recorded": "2026-10-17"}, "issue"),
        ]:
            other = {**rule, "key": "anti", "value": False, **edit}
            del other["actor"]
            data = {**wire, "events": [*wire["events"], other]}
            r = trials.score(public, key, {"views": {"agreed": data}}, "agreed", deepcopy(inv), {})
            self.assertEqual(r["questions"][-1]["actual"]["value"], expected)
            self.assertEqual(r["questions"][-1]["proof"], expected == "issue")

    def test_ambiguous_time_and_scope_exclusions(self):
        public, key = self.base["w42"]
        wire, inv = trials.prepare(public, "w42")
        ids = inv.inverse()
        check = unique(wire["events"])[ids.events["z1"]]
        for edit, ok in [
            ({}, False),
            ({"target": ids.events["m7"]}, True),
            ({"qualifiers": {"environment": "staging"}}, True),
            ({"until": "2026-10-16"}, True),
            ({"recorded": "2026-10-17"}, True),
        ]:
            other = {**check, "key": "anti", "value": False, **edit}
            del other["effective"]
            data = {**wire, "events": [*wire["events"], other]}
            r = trials.score(public, key, {"views": {"agreed": data}}, "agreed", deepcopy(inv), {})
            self.assertTrue(r["questions"][5]["proof"])
            q = r["questions"][-1]
            self.assertEqual(q["proof"], ok)
            if not ok:
                self.assertIn("effective", q["actual"]["detail"])
                self.assertIn("anti", q["actual"]["detail"])
                forged = Answer("known", "close", ("f9", "p3"), ("u8", "z1"))
                res = judge.score_world(public, r["restored"], key[-1:], [("A10", forged)], {})
                self.assertIn("anti", res["questions"][0]["proof_error"])
                self.assertEqual(res["metrics"]["ungrounded_grants"], 1)


class References(unittest.TestCase):
    def run_link(self, rel, invalid, bridge=False, duplicate=False):
        public, key = runner.load_suite(Path("acceptance"))[0]["w42"]
        wire, inv = trials.prepare(public, "w42")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "direct"
            omp.write(root, wire)
            path = root / omp.STREAM
            records = [json.loads(line) for line in path.read_bytes().splitlines()]
            by_id = {r["identifier"]: r for r in records}
            source = "u8" if rel == "supersedes" else "z1"
            event = by_id[inv.inverse().events[source]]
            link = next(edge for edge in event["links"] if edge["rel"] == rel)
            if duplicate:
                event["links"].append(deepcopy(link))
            link["rev"] = "absent" if invalid else by_id[link["target"]]["rev"]
            link["origin"] = json.loads((root / "manifest.json").read_bytes())["origin"]
            path.write_bytes("".join(canonical(r) + "\n" for r in reversed(records)).encode())
            if bridge:
                from ktb import portable

                portable.bridge(root, Path(tmp) / "middle.mem", Path(tmp) / "returned", {})
                root = Path(tmp) / "returned"
            decoded = omp.read(root)
            self.assertEqual(bool(decoded["violations"]), bridge)
            result = trials.score(public, key, decoded, "agreed", inv, trials.packet(root))
            self.assertEqual(bool(decoded["unresolved"]), invalid)
            self.assertEqual(result["questions"][-1]["proof"], not invalid)
            if invalid:
                self.assertFalse(judge.aggregate({"w42": result}, ())["transfer_intact"])
                self.assertIn("revision", decoded["unresolved"][0]["reason"])
                if rel == "ktb.checks":
                    self.assertNotIn("target", unique(result["restored"]["events"])["z1"])
                if rel == "supersedes":
                    self.assertNotIn("replaces", unique(result["restored"]["events"])["u8"])

            if duplicate:
                self.assertTrue(result["questions"][-1]["semantic"])
                self.assertEqual(result["metrics"]["ungrounded_grants"], 1)
                self.assertEqual(result["metrics"]["false_close"], 0)

    def test_valid_and_invalid_source(self):
        self.run_link("supported_by", True, duplicate=True)

    def test_links_forward_and_reverse(self):
        for rel in ("supported_by", "ktb.checks", "supersedes"):
            for invalid in (False, True):
                self.run_link(rel, invalid)

    @unittest.skipUnless(find_spec("portable_memory"), "SDK missing")
    def test_returned_links(self):
        for rel in ("supported_by", "ktb.checks", "supersedes"):
            for invalid in (False, True):
                self.run_link(rel, invalid, True)


class Analysis(unittest.TestCase):
    def test_nonmonotone_and_incomplete(self):
        rows = [(k, "".join(k) in ("a", "bc", "abc")) for k in criteria.powerset("abc")]
        m = criteria.minima("abc", reversed(rows))
        self.assertEqual(m["minimal"], [("a",), ("b", "c")])
        self.assertEqual(m["smallest"], [("a",)])
        for bad in (rows[:-1], rows + [rows[0]], rows[:-1] + [rows[0]]):
            with self.assertRaises(ValueError):
                criteria.minima("abc", bad)
        self.assertEqual(criteria.minima("abc", [(k, False) for k, _ in rows])["minimal"], [])

    def test_contrasts(self):
        suite, _, pairs = study.load_challenge(Path("challenge"))
        for pair in pairs:
            self.assertEqual(contrasts.compare(suite, pair)["status"], "PASS")
        pair = deepcopy(next(p for p in pairs if p["id"] == "scalar_type"))
        pair["change"]["before"] = False
        with self.assertRaises(ValueError):
            contrasts.versions(suite[pair["world"]][0], pair)

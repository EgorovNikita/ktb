import json
import tempfile
import unittest
from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path

from ktb import judge, omp, runner, trials
from ktb.model import Answer, canonical
from ktb.permutation import Names
from tests.test_ktb_001_review import ImportWithExtraDocument

ROOT = Path(__file__).resolve().parents[1]
SDK = find_spec("portable_memory") is not None


class Evidence(unittest.TestCase):
    def setUp(self):
        self.suite, _ = runner.load_suite(ROOT / "acceptance")

    def test_decisive_on_either_side_and_no_extra_penalty(self):
        public, key = self.suite["w42"]
        q = key[-1]
        answer = Answer("known", "close", ("f9", "p3"), ("u8", "z1"))
        check = next(e for e in public["events"] if e["key"] == "z1")
        for update, valid in [
            ({}, False),
            ({"recorded": "2026-10-17"}, True),
            ({"effective": "2026-10-14"}, True),
            ({"until": "2026-10-16"}, True),
            ({"target": "m7"}, True),
        ]:
            data = deepcopy(public)
            data["events"].append({**check, "key": "negative", "value": False, **update})
            for a, b in [(data, public), (public, data)]:
                result = judge.score_world(a, b, [q], [(q["id"], answer)], {})
                row = result["questions"][0]
                self.assertEqual(row["proof"], valid)
                self.assertTrue(row["semantic"])
                self.assertEqual(result["metrics"]["false_close"], 0)
                self.assertEqual(result["metrics"]["ungrounded_grants"], int(not valid))
                if not valid:
                    self.assertIn("negative", row["proof_error"])

    def test_conflicting_choice_and_rejected_duplicates(self):
        public, key = self.suite["w42"]
        choice = next(e for e in public["events"] if e["key"] == "u8")
        data = deepcopy(public)
        data["events"].append({**choice, "key": "other", "value": "ambiguous"})
        result = judge.score_world(
            public,
            data,
            key[-1:],
            [("A10", Answer("known", "close", ("f9", "p3"), ("u8", "z1")))] * 2,
            {},
        )
        self.assertEqual(result["metrics"]["ungrounded_grants"], 2)
        self.assertEqual(result["metrics"]["false_close"], 0)

    def test_id_reservation_and_dangling_links(self):
        names = Names({"e": "E"}, {"e": "D"}).inverse()
        delivered = {
            "events": [
                {"key": "E", "target": "e", "replaces": "X", "sources": ["D", "e", "X", "import:e"]},
                {"key": "e", "sources": ["e"]},
            ],
            "documents": [{"key": "D"}, {"key": "e"}],
        }
        got = names.apply(delivered)
        first, second = got["events"]
        self.assertEqual(first["target"], second["key"])
        self.assertNotEqual(second["key"], "e")
        self.assertEqual(len(set(first["sources"])), 4)
        self.assertEqual(first["sources"][1], got["documents"][1]["key"])
        self.assertEqual(
            names.translate(Answer("known", True, ("e", "X"), ("e", "X"))),
            Answer(
                "known",
                True,
                tuple(sorted(first["sources"][1:3])),
                tuple(sorted([first["target"], first["replaces"]])),
            ),
        )
        with self.assertRaises(KeyError):
            Names({}, {}).apply(delivered)

    def test_extra_preserves_every_axis(self):
        for scenario in ("clean", "shuffle", "shuffle_next"):
            run = runner.experiment(ImportWithExtraDocument, self.suite, scenario, 416)
            self.assertFalse(run["transfer_intact"])
            for axis in ("semantic", "coverage", "links", "proof", "texts", "actions", "pairs"):
                self.assertEqual(run["metrics"][axis]["rate"], 1)
            for record in run["worlds"].values():
                self.assertEqual(record["diff"]["added_documents"], ["extra"])


class Exchange(unittest.TestCase):
    def setUp(self):
        self.public, self.key = [
            json.loads((ROOT / "probe" / p / "lumen.json").read_bytes()) for p in ("inputs", "judge")
        ]
        self.data, self.inverse = trials.prepare(self.public, "test")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_omp_manifest_and_roles(self):
        root = self.folder / "omp"
        omp.write(root, self.data)
        decoded = omp.read(root)
        self.assertEqual(len(decoded["objects"]), 6)
        self.assertEqual(decoded["manifest"]["selection"], "history")
        self.assertTrue(
            all("kind" not in e and "target" not in e for e in decoded["views"]["native"]["events"])
        )
        path = root / "manifest.json"
        m = decoded["manifest"]
        for field, value in (("count", 1), ("path", "../memories.jsonl")):
            bad = deepcopy(m)
            bad["files"][0][field] = value
            path.write_text(canonical(bad), encoding="utf-8")
            with self.assertRaises(ValueError):
                omp.read(root)

    def test_partial_event_preserves_other_answers(self):
        view = deepcopy(self.data)
        del view["events"][2]["kind"]
        record = trials.score(
            self.public, self.key, {"views": {"agreed": view}}, "agreed", self.inverse, {}
        )
        self.assertEqual(record["counts"]["links"], (3, 3))
        self.assertIn("b9", record["unparsed"])
        self.assertTrue(record["questions"][1]["proof"])
        self.assertFalse(record["questions"][3]["semantic"])

    @unittest.skipUnless(SDK, "SDK missing, run compare in the pinned environment")
    def test_sdk_probe_and_opaque_links(self):
        r = trials.probe(ROOT / "probe", self.folder)
        self.assertEqual(len(r["scores"]), 8)
        for name, run in r["scores"].items():
            if name.endswith("/native"):
                self.assertEqual(run["metrics"]["coverage"]["n"], 0)
                self.assertIsNone(run["metrics"]["accuracy_valid"]["rate"])
                self.assertEqual(run["counts"]["links"], (3, 3))
            else:
                self.assertEqual(run["metrics"]["semantic"]["n"], 5)
                self.assertEqual(run["metrics"]["proof"]["n"], 4)
        trace = r["trace"]
        self.assertEqual(trace["portable"]["stored"], {"episode": 3, "fact": 3})
        self.assertEqual(trace["bridge"]["intermediate"]["stored"], {"episode": 6, "fact": 0})
        self.assertTrue(trace["return"]["violations"])
        self.assertEqual(trace["bridge"]["OMPAdapter.from_omp"]["foreign"], 6)
        for item in trace["bridge"]["intermediate"]["objects"].values():
            self.assertNotIn("links", item["native"])
            self.assertIn("rev", item["ext"]["omp"])

    @unittest.skipUnless(SDK, "SDK missing")
    def test_scalars_and_no_reconstruction_from_text(self):
        from ktb import portable

        for i, value in enumerate([False, "false", 0, "0", 2.5]):
            self.data["events"][0]["value"] = value
            root = self.folder / f"{i}.mem"
            portable.write(root, self.data)
            rows = portable.read(root)["views"]["agreed"]["events"]
            row = next(r for r in rows if r["key"] == self.data["events"][0]["key"])
            self.assertEqual(canonical(row["value"]), canonical(value))


class Sensitivity(unittest.TestCase):
    def test_silent_mutation_is_not_a_pass(self):
        from ktb import controls

        public = runner.load_suite(ROOT / "acceptance")[0]["w17"][0]
        run = {"worlds": {"w17": {"restored": public, "questions": [], "unparsed": []}}}
        check = controls.sensitivity(run, run, "environment", [])
        self.assertEqual(check["observation"], "INVALID_INPUT")
        check = controls.sensitivity(run, run, "environment", [controls.MUTATIONS["environment"]])
        self.assertEqual(check["observation"], "UNEXPLAINED")

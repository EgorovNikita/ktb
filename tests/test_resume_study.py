import gzip
import json
import tempfile
import unittest
from pathlib import Path

from ktb.resume.design import family
from ktb.resume.oracle import reference
from ktb.resume.score import Summary, line
from ktb.resume.study import freeze, manifest, replay, verify

SEED = "0"*32


class StudyTests(unittest.TestCase):
    def test_source_twins(self):
        cases = family("dev", 0, SEED)
        summary = Summary()
        for case in (next(cases), next(cases)):
            for obs in replay(case):
                summary.add(obs, case)
                if obs["method"] == "target":
                    self.assertEqual(obs["result"]["answer"], obs["truth"])
        self.assertIn("cold/4096/latest", summary.witness)
        self.assertNotIn("cold/4096/target", summary.witness)

    def test_oracle(self):
        case = next(family("dev", 0, SEED))
        q = case["questions"][1]
        cards = case["cards"]
        self.assertEqual(reference(cards, q)["stage"], "executed")
        self.assertEqual(reference(cards[::-1], q), reference(cards, q))
        self.assertEqual(reference(cards, dict(q, read=False))["sources"], [])
        goal = reference(cards, q)["goal"]
        self.assertEqual(reference(cards, dict(q, journal={goal: "pending"}))["next"], "reconcile")
        self.assertEqual(reference(cards, dict(q, as_of=0))["next"], "wait")

    def test_resealed_wrong_reference_same_step(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "study"
            freeze(out, "dev")
            self.assertFalse((out / "seed.txt").exists())
            case = next(family("dev", 0, SEED))
            (out / "seed.txt").write_bytes((SEED + "\n").encode())
            (out / "cases.jsonl").write_bytes(line(case))
            # The first full answer fits. Change only the source and recompute all file hashes.
            first = next(replay(case))
            answer = first["result"]["answer"]
            self.assertEqual(answer, first["truth"])
            answer["sources"] = ["substituted"]
            self.assertEqual(answer["next"], first["truth"]["next"])
            with gzip.open(out / "rows.jsonl.gz", "wb") as stream:
                stream.write(line(first))
            (out / "report.json").write_bytes(line({}))
            (out / "manifest.json").write_bytes(manifest(out))
            self.assertEqual(len(json.loads(manifest(out))), 5)
            with self.assertRaisesRegex(ValueError, "changed observation"):
                verify(out)

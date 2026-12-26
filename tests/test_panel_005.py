"""Public diagnostic coverage and provenance checks."""
import json
import tempfile
import unittest
from collections import Counter
from itertools import product
from pathlib import Path

from ktb import runner
from ktb.model import canonical
from review.check_panel import inspect
from review.fixtures import SNAPSHOT, fixtures


class ReviewPanel(unittest.TestCase):
    def test_require_private(self):
        for folder in ("public-005", "audit-005", "audit-second-005", "audit-third-005"):
            with self.assertRaisesRegex(ValueError, "fresh private mode required"):
                inspect(fixtures() / folder, require_private=True)
        with self.assertRaisesRegex(ValueError, "incomplete result"):
            with tempfile.TemporaryDirectory() as work:
                root = Path(work)
                (root/"report.json").write_text('{"mode":"private","status":"BLOCKED","attempts":0}')
                inspect(root, require_private=True)

    def test_recomputed_plan_digest_does_not_authorize_another_plan(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            report = json.loads((fixtures() / "audit-005/report.json").read_bytes())
            report["plan"]["field_pairs_per_axis"] = 4
            plan = canonical(report["plan"]).encode()
            report["plan_sha256"] = runner.digest(plan)
            (folder / "plan.json").write_bytes(plan)
            (folder / "report.json").write_bytes(canonical(report).encode())
            with self.assertRaisesRegex(ValueError, "unrecognized plan"):
                inspect(folder)

    def test_reconcile_all_seeded_runs(self):
        for folder in ("public-005", "audit-005", "audit-second-005", "audit-third-005"):
            row = inspect(fixtures() / folder)
            self.assertEqual(row["groups"], 1584 if folder == "public-005" else 2016)

    def test_five_operations_and_four_states(self):
        data = json.loads((fixtures() / "balanced-005/report.json").read_bytes())
        self.assertEqual(data["snapshot"], SNAPSHOT)
        self.assertEqual(
            data["script_sha256"], runner.digest(Path("review/balanced_005.py").read_bytes())
        )
        self.assertEqual(data["calls"], {"safe": 320, "stock": 320})
        self.assertEqual(len(data["observations"]), 160)
        for op in ("current", "reason", "verified", "release", "handover"):
            batch = [r for r in data["observations"] if r["operation"] == op]
            self.assertEqual(
                {i["states"] for i in batch}, {a + b for a, b in product("ABCD", repeat=2)} - {"DD"}
            )
            for axis in ("as_of", "attribute", "subject", "known_at"):
                rows = [r for r in batch if r["axis"] == axis]
                for n in (0, 1):
                    self.assertEqual(
                        Counter(r["states"][n] for r in rows), Counter(dict.fromkeys("ABCD", 2))
                    )
            for r in batch:
                a, b = r["sides"]
                self.assertEqual({k for k in a["query"] if a["query"][k] != b["query"][k]}, {r["axis"]})
                self.assertNotEqual(a["expected"]["sources"], b["expected"]["sources"])
                for state, side in zip(r["states"], r["sides"], strict=True):
                    expected = side["expected"]
                    if op == "current" and state in "AB":
                        self.assertEqual(
                            canonical(expected["value"]), "true" if state == "A" else '"true"'
                        )
                    for policy in ("stock", "safe"):
                        reply = side["answers"][policy]
                        for key in ("status", "value"):
                            self.assertEqual(canonical(reply[key]), canonical(expected[key]))
                        self.assertEqual(len(reply["sources"]), len(expected["sources"]))

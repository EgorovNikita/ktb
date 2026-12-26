"""Historical projections, current seed binding and the comparison trust boundary."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from review import fixtures, recount_005, recount_006, transfer_006


class Public(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "public"
        shutil.copytree(fixtures.fixtures() / "public-005", self.root)

    def test_fixed_reader_before_flags(self):
        path = self.root / "observations.json"
        rows = json.loads(path.read_bytes())
        rec = rows[0]["observations"]["latest_scoped"][0]
        rec["response"]["detail"] = "fabricated"
        path.write_bytes(recount_005.pack(rows))
        report = json.loads((self.root / "report.json").read_bytes())
        report["observations_sha256"] = recount_005.digest(rows)
        with self.assertRaisesRegex(ValueError, "calibration/latest_scoped observation 0 side 0"):
            recount_005.audit(self.root, report=report)

    def test_declared_seed_and_changed_record(self):
        known = recount_005.REFERENCES[416005]
        with self.assertRaisesRegex(ValueError, "seed 416006"):
            recount_005.bind_seed(416006, [], known)
        with self.assertRaisesRegex(ValueError, "seed type"):
            recount_005.bind_seed(416005.0, [], known)
        # Recompute the file identity after an edit outside of the reader reply.
        rows = json.loads((self.root / "observations.json").read_bytes())
        rows[0]["features"] = {"changed": True}
        with self.assertRaisesRegex(ValueError, "seed 416005"):
            recount_005.bind_seed(416005, rows, recount_005.digest(rows))

    def test_unseen_seed_regenerates_typed_projections(self):
        original = {"required": [{"value": True}]}
        with patch.object(recount_005, "population", return_value=[original]) as gen:
            recount_005.bind_seed(78, [original], "unused")
            gen.assert_called_once_with(78)
            with self.assertRaisesRegex(ValueError, "seed 78 at observation 0"):
                recount_005.bind_seed(78, [{"required": [{"value": 1}]}], "unused")


class Transfer(unittest.TestCase):
    def test_missing_inventory(self):
        with tempfile.TemporaryDirectory() as tmp, self.assertRaisesRegex(ValueError, "incomplete"):
            transfer_006.compare(Path(tmp), Path(tmp))

    def test_verified_data_is_the_data_ranked(self):
        plans = [
            {"seed": seed, "population": str(seed), "dirty": False, "tokenizers": {}}
            for seed in [416005, 416006]
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "summary.json"
            path.write_bytes(b"{}")

            def verify(spec, raw):
                # If ranking reads the path again, this corruption becomes visible.
                path.write_bytes(b"!")
                return {"development": {}, "fields": {}}

            with (
                patch.object(recount_006, "snapshot", side_effect=[(p, {}) for p in plans]),
                patch.object(recount_006, "verified_snapshot", side_effect=verify) as calls,
            ):
                self.assertEqual(transfer_006.compare(Path(tmp), Path(tmp))["development"]["stock"], [])
                self.assertEqual(calls.call_count, 2)
            with (
                patch.object(recount_006, "snapshot", side_effect=[(p, {}) for p in reversed(plans)]),
                self.assertRaisesRegex(ValueError, "unmatched"),
            ):
                transfer_006.compare(Path(tmp), Path(tmp))

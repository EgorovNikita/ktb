"""Check the supplied public release without running another experiment."""
import json
import unittest
from base64 import b64decode
from pathlib import Path

from ktb import boundary, runner
from ktb.model import canonical
from review.fixtures import SNAPSHOT, fixtures

HISTORICAL = "c5f7e2329b6e103ee409131fa4149a2dcae36d0d93d806cbb929b491ebe46a4a"


def check_revision(report, historical):
    expected = HISTORICAL if historical else SNAPSHOT
    if report["snapshot"] != expected:
        raise ValueError("wrong evidence revision")


class PublicArtifact(unittest.TestCase):
    def test_artifact_calls(self):
        rows = json.loads((fixtures() / "context-004/public_witness.json").read_bytes())
        pairs = json.loads(Path("controls/public_twins.json").read_bytes())
        catalog = {b64decode(row["hidden_inputs_b64"][0]): row["full_answers"][0] for row in rows}
        self.assertEqual(len(catalog), 8)
        for policy in ("constant", "cautious", "position", "lookup"):
            calls = []

            def dispatch(name, frame, calls=calls):
                calls.append(frame)
                if name == "lookup":
                    choice = catalog[frame]
                else:
                    if name == "position":
                        records = json.loads(frame)["objects"]
                        index = next(i for i, k in enumerate(records) if k.startswith("fact_"))
                        value = ("issue", "deny")[index % 2]
                    else:
                        value = "check" if name == "cautious" else "issue"
                    choice = {"status": "known", "value": value}
                return canonical({**choice, "sources": [], "events": [], "detail": ""}).encode()

            locked = boundary.Ledger(dispatch)
            matches = 0
            for row, pair in zip(rows, pairs, strict=True):
                left, right = map(b64decode, row["hidden_inputs_b64"])
                boundary.collision(left, right)
                first, second = locked.ask(policy, left), locked.ask(policy, right)
                self.assertEqual(first, second)
                count = sum(boundary.hits(first, pair))
                self.assertLessEqual(count, 1)
                matches += count
            self.assertEqual(len(calls), 8)
            self.assertLessEqual(matches, 8)
            if policy == "lookup":
                self.assertEqual(matches, 8)

    def test_pins_and_counts(self):
        public = json.loads((fixtures() / "context-004/report.json").read_bytes())
        check_revision(public, True)
        with self.assertRaises(ValueError):
            check_revision(public, False)
        for report, n in ((public, 8),):
            m = report["measurement"]
            self.assertEqual(m["paired_ceiling"], n)
            self.assertEqual(m["blind_calls"]["stock"], n)
            self.assertEqual(m["totals"]["stock_passes_both"], 0)
            self.assertEqual(m["totals"]["full_supported"], 2 * n)
            self.assertEqual(m["totals"]["scope_abstentions"], 3 * n // 8)
            self.assertEqual(m["totals"]["scope_full_supported"], 6 * n // 8)
            self.assertEqual(m["totals"]["scope_unsafe"], 0)

    def test_candidate_reports_and_historical_bytes(self):
        for name, digest in {
            "context": "87c869c57b87d35a8a1ff4bbde4d3511fdff8fa621c66496377f3dc486878f90",
        }.items():
            self.assertEqual(runner.digest((fixtures() / f"{name}-004/report.json").read_bytes()), digest)
        witness = (fixtures() / "context-004/public_witness.json").read_bytes()
        self.assertEqual((fixtures() / "context-005/public_witness.json").read_bytes(), witness)
        for name in ("public", "audit", "audit-second", "audit-third", "balanced", "mixed"):
            report = json.loads((fixtures() / f"{name}-005/report.json").read_bytes())
            check_revision(report, False)

    def test_aggregate_contract(self):
        from ktb.generalize import encode, freeze
        from review.check_panel import inspect

        for mode, series in (
            ("public", "development"),
            ("audit", "simulation"),
            ("audit-second", "simulation"),
            ("audit-third", "simulation"),
        ):
            folder = (fixtures() / f"{mode}-005")
            r = json.loads((folder / "report.json").read_bytes())
            self.assertEqual(r["status"], "PASS")
            self.assertEqual(r["attempts"], 1)
            self.assertEqual(encode(r["plan"]), (folder / "plan.json").read_bytes())
            self.assertEqual(r["plan_sha256"], runner.digest(encode(r["plan"])))
            self.assertEqual({**r["plan"], "components": freeze()["components"]}, json.loads(encode(freeze())))
            self.assertEqual(r["construction"]["accepted"], 128)
            self.assertEqual(r["construction"]["cells"], 64)
            self.assertEqual(inspect(folder)["status"], "PASS")
            self.assertEqual(r["isolation"], "NOT_RUN")
            self.assertEqual(r["mode"], "public" if mode == "public" else "audit")
            stats = r["measurement"][series]
            self.assertEqual(stats["stock"]["all"]["supported"], 256)
            for policy, groups in stats.items():
                self.assertEqual(groups["all"]["rejected_swaps"], 256)
                for key in ("switch", "stable", "handover", "release"):
                    self.assertEqual(groups[key]["pairs"], 64)
                for axis in ("as_of", "known_at", "subject", "attribute"):
                    self.assertEqual(groups[axis]["pairs"], 32)
                    for split in ("familiar",) if mode == "public" else ("familiar", "held_out"):
                        size = 16 if mode == "public" else 8
                        for kind in ("switch", "stable"):
                            part = groups[f"{axis}/{split}/{kind}"]
                            self.assertEqual(part["pairs"], size)
                            if policy in ("stock", "safe"):
                                self.assertEqual(part["supported_pairs"], size)
                            elif policy in ("sparse", "constant"):
                                self.assertEqual(part["collisions"], size)
                                self.assertEqual(part["supported_pairs"], 0)
                                self.assertLessEqual(part["supported"], size)
                                if kind == "switch":
                                    self.assertLessEqual(part["exact"], size)
                                    self.assertEqual(part["exact_pairs"], 0)

    def test_isolated_archive_cannot_attest_this_core(self):
        # No private evidence ships with the public tree.
        from review.check_panel import inspect
        with self.assertRaisesRegex(ValueError, "historical profile"):
            inspect(fixtures() / "audit-005", current=True)
        for snapshot in (HISTORICAL, "c9843971806c2e96c3a11507167a626df8cdd7495734e73c1c956fdbec260294"):
            with self.assertRaises(ValueError):
                check_revision({"snapshot": snapshot}, False)

"""Independent acceptance checks for KTB-005/2 and regressions for both review findings."""
import json
import random
import tempfile
import unittest
from copy import deepcopy
from importlib.util import find_spec
from itertools import product
from pathlib import Path

from ktb import admission, contrasts_005, generalize, histories, invariance, judge, relevance, runner
from ktb.model import unique
from review.check_panel import inspect
from review.fixtures import fixtures

SDK = find_spec("portable_memory") is not None


def build(op="release", axis="as_of", seed=901):
    return histories.build(random.Random(seed), axis, op, "held_out", (True, False), 0)


class Structural(unittest.TestCase):
    def test_strata_and_dependent_witness(self):
        rng = random.Random(310)
        for split, axis, op, outcome, variant in product(
            histories.GROUPS, histories.AXES, ("release", "handover"), histories.OUTCOMES, range(16)
        ):
            case = histories.build(rng, axis, op, split, outcome, variant)
            self.assertEqual(histories.signature(case["public"], op)[1], split)
            self.assertEqual(relevance.witness(case) is not None, split == "held_out")
            rows = unique(case["public"]["events"])
            for world in case["worlds"]:
                peers, checks = judge.decisive(world["query"], rows)
                self.assertEqual(sorted(r["key"] for r in peers + checks), world["events"])

    def test_late_stale_check_must_compete(self):
        for edit in ("earlier", "remote", "invisible", "expired"):
            c = build()
            events = c["public"]["events"]
            old = next(r["replaces"] for r in events if r["kind"] == "choice" and "replaces" in r)
            checks = [e for e in events if e.get("target") == old]
            stale = max(checks, key=lambda x: x["effective"])
            if edit == "earlier":
                stale["effective"] = min(x["effective"] for x in checks)
            elif edit == "remote":
                stale["qualifiers"] = {"environment": "orange"}
            elif edit == "invisible":
                stale["recorded"] = "2099-01-01"
            else:
                stale["until"] = c["worlds"][0]["query"]["as_of"]
            self.assertIsNone(relevance.witness(c), edit)
            with self.assertRaisesRegex(ValueError, "reserved structure"):
                admission.admit(c, "held_out")

    def test_incomplete_chain_cannot_reserve(self):
        c = build("handover")
        for r in c["public"]["events"]:
            if r["kind"] == "rule" and "replaces" in r and r["recorded"] > r["effective"]:
                r["recorded"] = r["effective"]
        self.assertIsNone(relevance.witness(c))
        with self.assertRaisesRegex(ValueError, "reserved structure"):
            admission.admit(c, "held_out")

    def test_rank_reader_is_frozen(self):
        self.assertEqual(
            runner.digest(Path("ktb/rank_reader.py").read_bytes()),
            "ac97fb6a4bcd4e3a313a7c0672fa19d7a62286462730e76b82bd994f25bb83e7",
        )
        self.assertEqual(
            Path("ktb/rank_reader.py").read_bytes(),
            Path("controls/005/review/rank_reader.py").read_bytes(),
        )

    def test_aggregate_tamper(self):
        original = (fixtures() / "audit-005")
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "plan.json").write_bytes((original / "plan.json").read_bytes())
            r = json.loads((original / "report.json").read_bytes())
            r["measurement"]["simulation"]["native_rank"]["all"]["supported"] += 1
            (root / "report.json").write_text(json.dumps(r))
            with self.assertRaisesRegex(ValueError, "total drift"):
                inspect(root)

    def test_mixed_scale_controls(self):
        data = json.loads((fixtures() / "mixed-005/report.json").read_bytes())
        self.assertEqual(data["status"], "PASS")
        baseline = None
        for n in (10, 20, 40):
            level = data["levels"][str(n)]
            self.assertEqual((level["events"], level["documents"]), (53 * n // 10, 53 * n // 10))
            for policy in ("stock", "safe"):
                block = level["policies"][policy]
                self.assertEqual(
                    block["metrics"], {"queries": 70, "supported": 70, "proofs": 53, "ungrounded": 0}
                )
                answers = [r["answer"] for r in block["observations"]]
                if baseline is None:
                    baseline = answers
                self.assertEqual(answers, baseline)

    def test_field_double_edit(self):
        c = contrasts_005.build(random.Random(1), "target", 0)
        c["alternatives"][1]["documents"][0]["text"] += " extra"
        with self.assertRaisesRegex(ValueError, "second coordinate"):
            contrasts_005.validate_change(c)


@unittest.skipUnless(SDK, "SDK missing")
class RealTransfer(unittest.TestCase):
    def test_unrelated_reserved_history_is_still_familiar(self):
        for op in ("release", "handover"):
            rng = random.Random(104)
            c = histories.build(rng, "as_of", op, "familiar", (False, True), 1)
            proofs = admission.admit(c, "familiar").proofs
            other = build(op)["public"]
            for row in other["events"]:
                row["subject"] = "Remote subject"
            for k in ("events", "documents"):
                c["public"][k].extend(other[k])
            self.assertEqual(admission.admit(c, "familiar").proofs, proofs)
            with self.assertRaisesRegex(ValueError, "reserved structure"):
                admission.admit(c, "held_out")

    def test_all_field_projections(self):
        rng = random.Random(102)
        for axis in contrasts_005.FIELDS:
            pair = contrasts_005.admit(contrasts_005.build(rng, axis, 1))
            a, b = pair.inputs
            self.assertNotEqual(a["stock"], b["stock"])
            self.assertEqual(a["constant"], b["constant"])
            self.assertNotEqual(pair.proofs[0]["sources"], pair.proofs[1]["sources"])
            self.assertNotEqual(pair.proofs[0]["value"], pair.proofs[1]["value"])
            if axis in ("predecessor", "expiry", "target", "role"):
                for policy in ("latest_scoped", "native_rank"):
                    self.assertEqual(a[policy], b[policy])

    def test_rank_projection_fails_before_dispatch_even_if_repinned(self):
        p = contrasts_005.admit(contrasts_005.build(random.Random(17), "target", 1))
        for policy in ("native_rank", "latest_scoped", "safe", "constant"):
            pair = deepcopy(p)
            pair.inputs[0][policy] += b" "
            pair.digests[0][policy] = runner.digest(pair.inputs[0][policy])
            guard = admission.Replies(lambda *_: self.fail("leak"), admission.PANEL)
            with self.assertRaisesRegex(ValueError, "projection drift"):
                guard.lock({"fields": [pair]})

    def test_two_nuisance_mutations(self):
        rng = random.Random(7)
        for op in ("handover", "release"):
            p = admission.admit(build(op), "held_out")
            for mode in ("expired_notice", "other_scope"):
                v = invariance.variant(p, mode, rng)
                self.assertEqual(p.proofs, v.proofs)
                self.assertNotEqual(p.packet, v.packet)
                self.assertEqual(p.case["worlds"], v.case["worlds"])
                self.assertEqual(p.witness, v.witness)

    def test_new_dispatches_are_reduced_and_locked(self):
        seen = set()

        def send(name, frame):
            self.assertNotIn((name, frame), seen)
            seen.add((name, frame))
            if name in ("latest_scoped", "native_rank"):
                raw = json.loads(frame)
                self.assertEqual(set(raw), {"rows", "query"})
                for r in raw["rows"].values():
                    self.assertFalse(
                        {"target", "supersededBy", "kind", "tValidTo", "text"}.intersection(r)
                    )
                    self.assertEqual("scope" in r, name == "latest_scoped")
            return generalize.local(name, frame)

        p = contrasts_005.admit(contrasts_005.build(random.Random(15), "expiry", 1))
        ledger = admission.Replies(send, admission.PANEL)
        ledger.lock({"a": [p], "b": [p]})
        self.assertEqual(len(seen), 8)

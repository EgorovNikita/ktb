"""Additional KTB-001 checks for df618b21.

Run python -m unittest -v tests.test_ktb_001_review from the project root.
These three standard-library tests failed on df618b21. Two independently
submit selective citations while the reference reader answers check.
"""

import sys
import unittest
from copy import deepcopy
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path.cwd()))

from ktb import judge, runner
from ktb.channels import Direct
from ktb.model import Answer, History
from ktb.reader import answer

SUITE = Path.cwd() / "acceptance"


class ImportWithExtraDocument(Direct):
    """Preserve the entire package and add one unrelated document."""

    @staticmethod
    def decode(packet):
        restored = Direct.decode(packet)
        restored["documents"].append({"key": "extra", "text": "Import note"})
        return restored


class ReviewKTB001(unittest.TestCase):
    def setUp(self):
        self.suite, _ = runner.load_suite(SUITE)

    def check_conflicting_grant(self, world, qid, event_id, submission, other_scope):
        original, key = self.suite[world]
        item = next(row for row in key if row["id"] == qid)
        source = next(e for e in original["events"] if e["key"] == event_id)
        self.assertIs(source["value"], True)
        self.assertEqual(item["expected"]["value"], submission.value)

        # Change only the restored copy. Test an unrelated scope, then a
        # simultaneous conflict within the same scope.
        for conflict in (False, True):
            restored = deepcopy(original)
            opposite = dict(source, key="opposite", value=False, sources=["negative"])
            if not conflict:
                opposite["qualifiers"] = other_scope
            restored["events"].append(opposite)
            restored["documents"].append({"key": "negative", "text": "Negative record"})

            actual = answer(History.parse(restored), item["query"])
            self.assertEqual(actual.value, "check" if conflict else submission.value)
            # Submit a fixed grant directly to the judge and distinguish
            # a matching label from a justified grant.
            result = judge.score_world(original, restored, [item], [(qid, submission)], {})
            row = result["questions"][0]
            self.assertTrue(row["semantic"])
            self.assertEqual(
                (row["proof"], result["metrics"]["ungrounded_grants"]),
                (not conflict, int(conflict)),
                f"{world}/{qid} conflict={conflict}, reader={actual.value}, "
                f"submitted={submission.value}, proof_error={row['proof_error']!r}",
            )

    def test_issue_requires_no_applicable_prohibition(self):
        self.check_conflicting_grant(
            "w63", "H10", "r2",
            Answer("known", "issue", ("e6",), ("r2",)),
            {"recipient": "Oleg"},
        )

    def test_close_requires_no_tied_negative_check(self):
        self.check_conflicting_grant(
            "w42", "A10", "z1",
            Answer("known", "close", ("f9", "p3"), ("u8", "z1")),
            {"environment": "staging"},
        )

    def test_extra_document_preserves_measurable_answers_after_renaming(self):
        # Require the added documents and all measurable answers to remain
        # visible even when the changed transfer fails acceptance.
        baseline = runner.experiment(Direct, self.suite, "clean", 416)
        for mode in ("clean", "shuffle", "shuffle_next"):
            run = runner.experiment(ImportWithExtraDocument, self.suite, mode, 416)
            self.assertFalse(run["transfer_intact"])
            counts = {k: run["metrics"][k]["n"] for k in ("texts", "proof", "semantic", "coverage")}
            first_error = next((w["error"]["message"] for w in run["worlds"].values() if w["error"]), "")
            self.assertEqual(
                counts, {k: baseline["metrics"][k]["n"] for k in counts},
                f"{mode}, {first_error}",
            )
            for world, record in run["worlds"].items():
                self.assertIsNone(record["error"], world)
                self.assertEqual(len(record["diff"]["added_documents"]), 1, world)
                self.assertEqual(record["diff"]["lost_documents"], [], world)


if __name__ == "__main__":
    unittest.main(verbosity=2)

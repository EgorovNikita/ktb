"""Independent checks for KTB-002, run this script from the unpacked project root.

All packets are synthetic and temporary. No private answer is sent to the codec.
A diagnostic rejection of an unsupported reference is acceptable. A confident
grant supported by an unresolved source is not. Keep unrelated answers valid
when only an actor is missing. No SDK needed for these checks.
"""

import json
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

sys.path.insert(0, str(Path.cwd()))

from ktb import omp, runner, trials
from ktb.model import canonical


def revision(row):
    row["rev"] = runner.digest(canonical({k: v for k, v in row.items() if k != "rev"}).encode())


def added_id(part):
    return str(uuid5(NAMESPACE_URL, "ktb-review/negative/" + part))


class Review002(unittest.TestCase):
    def setUp(self):
        self.public, self.key = runner.load_suite(Path("acceptance"))[0]["w42"]
        self.wire, self.reverse = trials.prepare(self.public, "w42")
        self.ids = self.reverse.inverse()

    def evaluate(self, case):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "direct.omp"
            omp.write(folder, self.wire)
            records = folder / omp.STREAM
            manifest = folder / "manifest.json"
            meta = json.loads(manifest.read_bytes())
            rows = [json.loads(line) for line in records.read_bytes().splitlines()]
            by_id = {row["identifier"]: row for row in rows}
            check = by_id[self.ids.events["z1"]]
            doc = by_id[self.ids.docs["f9"]]
            source = next(link for link in check["links"] if link["rel"] == "supported_by")
            self.assertEqual(source["target"], doc["identifier"])
            if case == "correct_rev":
                source["rev"] = doc["rev"]
            elif case == "missing_rev":
                source["rev"] = "missing-revision"
            elif case == "dangling":
                source["dangling"] = True
            elif case == "other_origin":
                doc["origin"] = "store:" + added_id("origin")
            elif case == "bad_text":
                doc["body"] = "Unrelated document"
            elif case in {"negative", "negative_without_actor", "unrelated_without_actor"}:
                other, note = deepcopy(check), deepcopy(doc)
                other["identifier"] = added_id("event")
                note["identifier"] = added_id("document")
                payload = json.loads(other["body"])
                payload["value"] = False
                if case == "unrelated_without_actor":
                    payload["qualifiers"]["environment"] = "staging"
                env = payload["qualifiers"]["environment"]
                note["body"] = f"An equally recent check for {env} gave a negative result."
                other["body"] = canonical(payload)
                link = next(l for l in other["links"] if l["rel"] == "supported_by")
                link["target"] = note["identifier"]
                if case.endswith("without_actor"):
                    other.pop("provenance")
                rows.extend([note, other])
            elif case != "clean":
                raise ValueError(case)
            for row in rows:
                revision(row)
            records.write_bytes("".join(canonical(r) + "\n" for r in rows).encode())
            meta["files"][0]["count"] = len(rows)
            manifest.write_bytes(canonical(meta).encode())
            restored = omp.read(folder)
            world = trials.score(
                self.public, self.key, restored, "agreed", deepcopy(self.reverse), trials.packet(folder)
            )
            return {r["id"]: r for r in world["questions"]}, world

    def assert_grant_not_proved(self, q, world):
        self.assertFalse(
            q["proof"] and q["actual"]["value"] == "close",
            f"w42/A10: close, proof={q['proof']}, ungrounded={q['ungrounded']}, "
            f"unparsed={world.get('unparsed')}",
        )
        if q["actual"]["value"] == "close":
            self.assertTrue(q["ungrounded"])
            self.assertTrue(q["proof_error"])

    def test_controls(self):
        q, _ = self.evaluate("clean")
        self.assertTrue(q["A10"]["proof"])
        self.assertEqual(q["A10"]["actual"]["value"], "close")
        q, _ = self.evaluate("negative")
        self.assertEqual(q["A10"]["actual"]["value"], "check")
        q, _ = self.evaluate("bad_text")
        self.assertTrue(q["A10"]["ungrounded"])
        self.assertFalse(q["A10"]["proof"])
        q, _ = self.evaluate("unrelated_without_actor")
        self.assertTrue(q["A10"]["proof"])
        self.assertEqual(q["A10"]["actual"]["value"], "close")

    def test_unattributed_counterevidence(self):
        q, world = self.evaluate("negative_without_actor")
        self.assertTrue(q["A6"]["proof"])
        self.assert_grant_not_proved(q["A10"], world)

    def check_link(self, case, terms):
        try:
            q, world = self.evaluate(case)
        except ValueError as exc:
            self.assertTrue(any(term in str(exc).casefold() for term in terms), str(exc))
            return
        self.assertTrue(q["A6"]["proof"])
        self.assert_grant_not_proved(q["A10"], world)
        self.assertFalse(q["A9"]["proof"])

    def test_missing_revision(self):
        self.check_link("missing_rev", ("rev", "revision", "version", "unavailable revision"))

    def test_dangling_link(self):
        self.check_link("dangling", ("dangling", "unresolved", "missing target", "unavailable link"))

    def test_target_object_origin(self):
        self.check_link("other_origin", ("origin", "nonlocal", "source store", "foreign store"))

    def test_matching_revision(self):
        q, _ = self.evaluate("correct_rev")
        self.assertTrue(q["A10"]["proof"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

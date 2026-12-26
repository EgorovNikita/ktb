import json
import unittest
from copy import deepcopy
from pathlib import Path

from ktb.channels import CHANNELS
from ktb.model import History
from ktb.reader import answer
from ktb.runner import verify

SUITE = Path(__file__).resolve().parents[1] / "acceptance"


class Contract(unittest.TestCase):
    def test_public_fixtures(self):
        for path in (SUITE / "inputs").glob("*.json"):
            original = json.loads(path.read_bytes())
            key = json.loads((SUITE / "judge" / path.name).read_bytes())
            for name, codec in CHANNELS.items():
                with self.subTest(path=path, channel=name):
                    copy = deepcopy(original)
                    packet = codec.encode(copy)
                    self.assertIsInstance(packet, bytes)
                    copy["events"].clear()
                    copy["documents"].clear()
                    restored = codec.decode(packet)
                    self.assertEqual(restored, original)
                    history = History.parse(restored)
                    for item in key:
                        result = answer(history, item["query"])
                        expected = item["expected"]
                        self.assertEqual(result.status, expected["status"])
                        self.assertIs(type(result.value), type(expected["value"]))
                        self.assertEqual(result.value, expected["value"])
                        self.assertEqual(set(result.sources), set(expected["sources"]))

    def test_complete_run(self):
        report = verify(SUITE, 416)
        self.assertEqual(report["status"], "PASS", report["failures"])
        for runs in report["channels"].values():
            self.assertEqual(runs["clean"]["metrics"]["semantic"]["n"], 40)
            self.assertEqual(runs["environment"]["metrics"]["false_close"], 1)
            self.assertEqual(runs["permission"]["metrics"]["false_issue"], 1)
            self.assertEqual(runs["wrong_source"]["proof_losses"], ["w17/A5"])
            for name in ("texts", "links", "both"):
                self.assertEqual(runs[name]["metrics"]["proof"]["n"], 0)
                self.assertEqual(runs[name]["metrics"]["ungrounded_grants"], 2)

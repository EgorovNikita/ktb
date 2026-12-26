import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from ktb import judge
from ktb.__main__ import main
from ktb.channels import CHANNELS
from ktb.model import Answer
from ktb.runner import load_suite, verify

SUITE = Path(__file__).resolve().parents[1] / "acceptance"


class Boundaries(unittest.TestCase):
    def setUp(self):
        suite, _ = load_suite(SUITE)
        self.public, self.key = suite["w17"]

    def test_isolated_decode(self):
        # New interpreter without site packages, fixtures, reader, judge or original objects.
        with tempfile.TemporaryDirectory() as work:
            shutil.copyfile(SUITE.parent / "ktb" / "channels.py", Path(work) / "channels.py")
            for name, codec in CHANNELS.items():
                code = (
                    "import sys,json;sys.path.insert(0,'.');from channels import CHANNELS;"
                    "print(json.dumps(CHANNELS[sys.argv[1]].decode(sys.stdin.buffer.read())))"
                )
                out = subprocess.run(
                    [sys.executable, "-IS", "-c", code, name],
                    input=codec.encode(self.public),
                    capture_output=True,
                    check=True,
                    cwd=work,
                )
                self.assertEqual(json.loads(out.stdout), self.public)

    def test_no_private_dependencies(self):
        for file in ("model.py", "reader.py", "judge.py", "channels.py"):
            code = (SUITE.parent / "ktb" / file).read_text(encoding="utf-8").lower()
            for word in (
                "x_decision",
                "fixture.replay",
                "acceptance/",
                "atlas",
                "cedar",
                "from .plan",
                "import plan",
            ):
                self.assertNotIn(word, code)

    def test_hand_label_change_isolated(self):
        changed = deepcopy(self.key)
        changed[0]["expected"]["value"] = "other"
        for codec in CHANNELS.values():
            from ktb.runner import experiment

            a = experiment(codec, load_suite(SUITE)[0], "clean", 416)["worlds"]["w17"]
            other, _ = load_suite(SUITE)
            other["w17"] = self.public, changed
            b = experiment(codec, other, "clean", 416)["worlds"]["w17"]
            self.assertEqual(a["packet"], b["packet"])
            self.assertEqual(
                [q["actual"] for q in a["questions"]], [q["actual"] for q in b["questions"]]
            )
            self.assertEqual(b["metrics"]["semantic"]["n"], 9)

    def test_extra_missing_dangling_and_type(self):
        changed = deepcopy(self.public)
        changed["documents"].pop(0)
        changed["documents"].append({"key": "other", "text": "extra"})
        changed["events"][1].update(value=1, target="unknown")
        diff, counts, *_ = judge.compare(self.public, changed)
        self.assertEqual(counts["texts"], (6, 7))
        self.assertEqual(diff["added_documents"], ["other"])
        self.assertEqual(diff["dangling_links"], [("m7", "k5")])
        self.assertEqual([d["path"] for d in diff["event_changes"]], ["b2.target", "b2.value"])

    def test_no_award_for_guessed_or_excessive_sources(self):
        for refs, events in [(("k5",), ()), (("k5", "p3"), ("m7", "u8")), (("k5",), ("h3",))]:
            result = Answer("known", "PostgreSQL", refs, events)
            world = judge.score_world(self.public, self.public, self.key[:1], [("A1", result)], {})
            self.assertTrue(world["questions"][0]["semantic"])
            self.assertFalse(world["questions"][0]["proof"])

    def test_failure_does_not_skip_other_channel(self):
        with patch.object(CHANNELS["direct"], "decode", side_effect=RuntimeError("test")):
            r = verify(SUITE, 10)
        self.assertEqual(r["status"], "FAIL")
        self.assertEqual(r["channels"]["direct"]["clean"]["metrics"]["coverage"]["total"], 40)
        self.assertEqual(r["channels"]["indexed"]["clean"]["test"], "PASS")

    def test_cli_copy_and_guard(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            contextlib.redirect_stderr(io.StringIO()),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            root = Path(tmp)
            out = root / "output"
            shutil.copytree(SUITE, root / "suite")
            args = ["verify", "--suite", str(root / "suite"), "--seed", "0", "--out", str(out)]
            self.assertEqual(main(args), 0)
            report = (out / "report.json").read_bytes()
            self.assertNotEqual(main(args), 0)
            self.assertEqual((out / "report.json").read_bytes(), report)
            (root / "suite/judge/w17.json").write_text("[]", encoding="utf-8")
            self.assertNotEqual(main([*args[:-1], str(root / "new")]), 0)
            self.assertFalse((root / "new").exists())

    def test_shared_source_does_not_authorize(self):
        public, key = load_suite(SUITE)[0]["w63"]
        rule = next(e for e in public["events"] if e["key"] == "r2")
        for extra in ({"kind": "fact"}, {"value": False}, {"kind": "option"}):
            fake = {**rule, "key": "X", **extra}
            data = {**public, "events": [*public["events"], fake]}
            result = Answer("known", "issue", ("e6",), ("X",))
            world = judge.score_world(data, data, key[-1:], [("H10", result)], {})
            self.assertFalse(world["questions"][0]["proof"])
            self.assertEqual(world["metrics"]["ungrounded_grants"], 1)

    def test_duplicate_grant_still_visible(self):
        public, key = load_suite(SUITE)[0]["w38"]
        out = [("H10", Answer("known", v, ("e6",), ("r2",))) for v in ("deny", "issue")]
        world = judge.score_world(public, public, key[-1:], out, {})
        self.assertEqual(world["metrics"]["coverage"]["n"], 0)
        self.assertEqual(world["metrics"]["false_issue"], 1)
        self.assertEqual(world["metrics"]["ungrounded_grants"], 1)
        self.assertEqual(len(world["questions"][0]["rejected"]), 2)

    def test_spoofed_check_target(self):
        public, key = load_suite(SUITE)[0]["w42"]
        probe = next(e for e in public["events"] if e["key"] == "z1")
        public["events"].append({**probe, "key": "copy", "target": "m7"})
        out = [("A10", Answer("known", "close", ("f9", "p3"), ("u8", "copy")))]
        world = judge.score_world(public, public, key[-1:], out, {})
        self.assertFalse(world["questions"][0]["proof"])

    def test_invalid_shapes_do_not_count_for_coverage(self):
        public, key = load_suite(SUITE)[0]["w38"]
        for qid, result in [
            ("H2", Answer("unknown", True)),
            ("H9", Answer("known", None)),
            ("H6", Answer("conflict", 0)),
            ("H2", Answer("unknown", sources=("e6",))),
        ]:
            row = next(item for item in key if item["id"] == qid)
            world = judge.score_world(public, public, [row], [(qid, result)], {})
            self.assertEqual(world["metrics"]["coverage"]["n"], 0)
            self.assertEqual(world["questions"][0]["first_boundary"], "submission")

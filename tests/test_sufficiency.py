"""Check the sender boundary, three single edits and whole-vector scoring."""

import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import call, patch

from ktb.direct.panel import pack
from ktb.sufficiency import design, judge, measure, run, wire


class Sufficiency(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases, cls.queries = design.generate()
        cls.requests = judge.instructions(cls.queries)

    def test_control_pairs_over_stdin(self):
        # A broken link, a tie and a mixed vote. Every pair differs in one scalar.
        observed = {}
        for i in (145, 225, 157, 159, 149):
            case = self.cases[i]
            transfer, names = judge.checked(case["history"], "short", "decimal_ids", "full")
            raw = {}
            for task, text in self.requests["10"].items():
                message = transfer + text
                result = subprocess.check_output(
                    [sys.executable, "-B", "-S", "-m", "ktb.sufficiency", "read"], input=message.encode()
                )
                self.assertEqual(result.decode(), wire.read(message))
                raw[task] = result.decode()
            actual, grades = judge.grade(case, self.queries["10"], "10", names, raw)
            self.assertTrue(grades["action"] and grades["release"] and grades["memory"])
            observed[i] = actual
        for a, b, pos, field in (
            (145, 225, 0, "recorded"),
            (157, 159, 2, "recorded"),
            (159, 149, 2, "value"),
        ):
            source = deepcopy(self.cases[a]["history"])
            target = self.cases[b]["history"]
            source["events"][pos][field] = target["events"][pos][field]
            self.assertEqual(pack(source), pack(target))
        self.assertEqual(observed[145]["release"], observed[225]["release"])
        self.assertEqual(observed[145]["memory"]["implementation"], "observed")
        self.assertEqual(observed[225]["memory"]["status"], "conflict")
        self.assertEqual([len(observed[i]["release"]["events"]) for i in (157, 159)], [2, 3])
        self.assertEqual(observed[159]["memory"]["trace"]["issue"], "ambiguous")
        self.assertEqual(observed[159]["memory"], observed[149]["memory"])
        self.assertEqual(
            [observed[i]["release"]["value"] for i in (157, 159, 149)], ["close", "close", "check"]
        )

    def test_exact_dispatch_and_collision(self):
        for mode, i, j, day in (
            ("drop", 145, 225, "10"),
            ("cut10", 225, 305, "11"),
            ("cut10_11", 65, 145, "09"),
        ):
            pair = [self.cases[i], self.cases[j]]
            args = (self.queries, self.requests, "short", "positional", mode)
            with patch.object(wire, "read", wraps=wire.read) as dispatch:
                rows, _, counts = run.evaluate(pair, *args)
            message = rows[0]["transfer"]
            self.assertEqual(message, rows[1]["transfer"])
            self.assertEqual(
                dispatch.call_args_list,
                [call(message + text) for tasks in self.requests.values() for text in tasks.values()],
            )
            self.assertEqual(counts["release"], 6)
            self.assertFalse(rows[1]["scores"][day]["memory"])
            self.assertTrue(rows[1]["scores"][day]["false_confirmation"])

    def test_all_bounds(self):
        gold = measure.vectors(self.cases)
        expected = ((160, 160, 80), (320, 240, 160), (320, 320, 240), (320, 320, 320))
        for index, mode in enumerate(design.MODES):
            groups = measure.canonical(self.cases, mode)
            self.assertEqual(len(groups), (index + 1) * 80)
            sample = {key: list(v) for key, v in gold.items()}
            for group in groups:
                for v in sample.values():
                    for i in group:
                        v[i] = v[group[0]]
            matrix, _ = measure.analyze(mode, groups, gold, sample)
            for cell in matrix:
                m = expected[index][design.FAMILIES.index(cell["family"])]
                best = {"release": 320, "both": m, "memory": m, "history": len(groups)}[cell["profile"]]
                self.assertEqual(cell["best"], best)
                self.assertEqual(cell["sufficient"], best == 320)
                self.assertEqual(cell["witness"] is None, best == 320)
        self.assertEqual(measure.partition([b"abc", b"b", b"abc", b"a"]), [[0, 2], [1], [3]])
        with self.assertRaisesRegex(ValueError, "empty"):
            measure.partition([])

    def test_sender_mutations(self):
        encode = wire.encode
        source = self.cases[145]["history"]
        for change in ("mutation", "header", "threshold", "extra"):

            def corrupt(h, w, a, m, change=change):
                text, mapping = encode(h, w, a, m)
                if change == "mutation":
                    h["events"][0]["value"] = "hint"
                if change == "header":
                    text = "hint\n" + text
                if change == "threshold":
                    text = text.replace("<= 2025-03-10", "<= 2025-03-11")
                if change == "extra":
                    text = text.replace("Log 2", "Log 3")
                return text, mapping

            with patch.object(wire, "encode", corrupt), self.assertRaises(ValueError):
                judge.checked(source, "original", "direct", "cut10")

        def leak(q, profile):
            q["answer"] = "close"
            return pack(q)

        with patch.object(wire, "request", leak), self.assertRaisesRegex(ValueError, "mutated question"):
            judge.instructions(self.queries)

    def test_wrong_document_and_trace(self):
        case = self.cases[145]
        text, names = judge.checked(case["history"], "original", "direct", "full")
        replies = {p: wire.read(text + q) for p, q in self.requests["10"].items()}
        for field in ("evidence_source", "trace"):
            obj = json.loads(replies["memory"])
            if field == "trace":
                obj[field]["records"].reverse()
            else:
                obj[field] = obj["decision_source"]
            _, scores = judge.grade(
                case, self.queries["10"], "10", names, dict(replies, memory=pack(obj))
            )
            self.assertTrue(scores["action"] and scores["wrong_links"])
            self.assertFalse(scores["memory"])

    def test_resealed_files(self):
        # Exercise the same byte comparison on a small evidence set.
        source = run.line(self.cases[145])
        files = {
            "cases.jsonl": source,
            "summary.json": run.line({"best": 160}),
            "classes.json": run.line([[0, 1]]),
        }
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            expected = dict(files, **{"complete.json": run.seal(files)})
            for name, blob in (
                ("cases.jsonl", b""),
                ("cases.jsonl", source * 2),
                ("cases.jsonl", source.replace(b"true", b"1")),
                ("classes.json", run.line([[0], [1]])),
                ("summary.json", run.line({"best": 159})),
            ):
                forged = {**files, name: blob}
                forged["complete.json"] = run.seal(forged)
                for key, value in forged.items():
                    (path / key).write_bytes(value)
                with self.assertRaisesRegex(ValueError, "changed " + name):
                    run.compare_saved(path, expected)

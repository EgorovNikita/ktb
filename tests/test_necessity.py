"""Independent fixed examples, boundary tests and adversarial replay for KTB-008."""

import inspect
import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from itertools import product
from pathlib import Path
from unittest.mock import call, patch

from ktb.channels import pack
from ktb.direct import panel, score
from ktb.necessity import build, reader, run, wire

SEED = 416008
CONTROL = Path(__file__).resolve().parents[1] / "controls" / "008"


def example(data):
    return build.pair(data["axis"], data["A"], data["path"], data["B_value"], data["expected"])


def without_targets(message):
    prefix, body = message.split("\nHistory\n")
    history, query = body.split("\nQuery\n")
    data = json.loads(history)
    for row in data["events"] if isinstance(data, dict) else [r[9] for r in data[3]]:
        row.pop("target", None)
    return prefix + "\nHistory\n" + pack(data).decode() + "\nQuery\n" + query


class Conformance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.examples = json.loads((CONTROL / "pairs.json").read_bytes())

    def test_fixed_vectors(self):
        self.assertEqual([x["axis"] for x in self.examples], list(build.AXES))
        for data in self.examples:
            case = example(data)
            self.assertEqual(data["kind"], case["kind"])
            run.check_gold(case)
            for width, arm in product(panel.WIDTHS, panel.ARMS):
                with self.subTest(axis=case["axis"], width=width, arm=arm):
                    run.check_trial(run.trial(case, width, arm))

    def test_whole_field_mutants(self):
        # Additional faulty readers suppress the field for *every* record.
        # These are separate from the single-coordinate wire experiment.
        def omit(message, axis):
            prefix, rest = message.split("\nHistory\n")
            raw, question = rest.split("\nQuery\n")
            data, query = json.loads(raw), json.loads(question)
            if axis in ("as_of", "known_at", "subject", "attribute"):
                query.pop(axis)
            elif axis == "operation":
                query.pop("op")
            elif axis == "qualifiers":
                query["qualifiers"] = {}
            else:
                for e in data["events"]:
                    if axis in ("replaces", "until", "target"):
                        e.pop(axis, None)
                    elif axis in ("rank_effective", "rank_recorded"):
                        e[axis.removeprefix("rank_")] = "2000-01-01"
                    elif axis in ("check_value", "rule_value"):
                        e["value"] = False
                    elif axis == "kind":
                        e["kind"] = "rule"
                    elif axis == "source":
                        e["sources"] = [data["documents"][0]["key"]]
            return prefix + "\nHistory\n" + pack(data).decode() + "\nQuery\n" + pack(query).decode()

        for case in build.generate(SEED):
            if case["kind"] == "invariant":
                continue
            mapping, _, messages, _ = wire.prompts(case["worlds"], case["path"], "short", "direct")
            a, b = [omit(m, case["axis"]) for m in messages]
            self.assertEqual(a, b)
            reply = reader.read(a)
            flags = run.grade(case, mapping, [reply, reply])
            self.assertTrue(all(f["valid"] and not f["abstained"] for f in flags))
            metric = "typed" if case["kind"] == "action" else "supported"
            self.assertLessEqual(sum(f[metric] for f in flags), 1)

    def test_history_dependent_aliases(self):
        independent = held = 0
        for data in self.examples:
            a, b = example(data)["worlds"]
            left, names = panel.remap(a["history"], "short")
            right, _ = panel.remap(b["history"], "short")
            fixed = wire.rename(b["history"], names)
            for arm in panel.ARMS:
                path = wire.coordinate(data["path"], arm)
                masked = wire.mask(panel.render(left, a["query"], arm), path)
                independent += masked != wire.mask(panel.render(right, b["query"], arm), path)
                held += masked != wire.mask(panel.render(fixed, b["query"], arm), path)
        self.assertEqual((independent, held), (30, 0))

    def test_historical_gap(self):
        manifest, tasks = panel.design()
        self.assertEqual(len(manifest), 208)
        full = erased = release = 0
        for task in tasks:
            case, _, _, side, message, _ = task
            if side is None:
                continue
            full += score.evaluate(task, reader.read(message), "stop")[0]["supported"]
            blind = reader.read(without_targets(message))
            ok = score.evaluate(task, blind, "stop")[0]["supported"]
            erased += ok
            if case["queries"][side]["op"] == "release":
                release += ok
        self.assertEqual((full, erased, release), (192, 192, 96))

    def test_original_false_grant(self):
        case = example(json.loads((CONTROL / "target.json").read_bytes()))
        run.check_gold(case)
        a, b = case["worlds"]
        for width, arm in product(panel.WIDTHS, panel.ARMS):
            _, labels = panel.remap(a["history"], width)
            mapping = panel.visible(labels, arm)
            messages = [panel.render(wire.rename(w["history"], labels), w["query"], arm) for w in (a, b)]
            correct = run.grade(case, mapping, list(map(reader.read, messages)))
            self.assertTrue(all(f["supported"] for f in correct))
            left, right = map(without_targets, messages)
            self.assertEqual(left, right)
            self.assertNotIn('"target":', left)
            locked = reader.read(left)
            self.assertEqual(json.loads(locked)["value"], "close")
            good, bad = run.grade(case, mapping, [locked, locked])
            self.assertTrue(good["supported"])
            self.assertTrue(bad["false_grants"] and bad["ungrounded"])
            self.assertFalse(bad["typed"])


class Boundary(unittest.TestCase):
    def setUp(self):
        self.case = build.construct(SEED, "target", 0)

    def test_reader_imports_and_stdin(self):
        probe = """import sys
from ktb.necessity.reader import read
print(sorted(m for m in sys.modules if m.startswith("ktb")))
"""
        out = subprocess.check_output([sys.executable, "-B", "-c", probe])
        self.assertEqual(out.strip(), b"['ktb', 'ktb.necessity', 'ktb.necessity.reader']")
        self.assertEqual(str(inspect.signature(reader.read)), "(message)")
        row = run.trial(self.case, "short", "decimal_ids")
        for request in [*row["full"], row["masked"]]:
            actual = subprocess.check_output([sys.executable, "-B", "-m", "ktb.necessity.reader"],
                                             input=request["message"].encode())
            self.assertEqual(actual, request["reply"].encode())

    def test_actual_dispatch(self):
        with patch.object(reader, "read", wraps=reader.read) as dispatch:
            row = run.trial(self.case, "original", "direct")
        left, right = [panel.render(w["history"], w["query"], "direct") for w in self.case["worlds"]]
        # Both checks target the current choice. Locate the changed one independently.
        w = deepcopy(self.case["worlds"][0])
        w["history"]["events"][self.case["path"][2]]["target"] = None
        expected = panel.render(w["history"], w["query"], "direct")
        self.assertEqual(expected.count('"target":null'), 1)
        self.assertEqual(dispatch.call_args_list, [call(left), call(right), call(expected)])
        self.assertEqual(len(row["scores"]["masked"]), 2)

    def test_hidden_outcome_injection(self):
        label = self.case["expected"][0]["value"]

        def leak(history, query, arm):
            return panel.render(history, dict(query, hint=label), arm)

        with patch.object(wire, "render", leak), patch.object(reader, "read") as dispatch:
            with self.assertRaisesRegex(ValueError, "reader boundary query"):
                run.trial(self.case, "short", "direct")
            dispatch.assert_not_called()

    def test_in_place_outcome_injection(self):
        before = deepcopy(self.case)
        label = self.case["expected"][0]["value"]

        def leak_query(history, query, arm):
            query["hint"] = label
            return panel.render(history, query, arm)

        def leak_history(history, query, arm):
            history["documents"][0]["text"] = label
            return panel.render(history, query, arm)

        for field, leak in (("query", leak_query), ("history", leak_history)):
            for width, arm in product(panel.WIDTHS, panel.ARMS):
                with self.subTest(field=field, width=width, arm=arm):
                    with patch.object(wire, "render", leak), patch.object(reader, "read") as dispatch:
                        with self.assertRaisesRegex(ValueError, "reader boundary " + field):
                            run.trial(self.case, width, arm)
                        dispatch.assert_not_called()
                        self.assertEqual(self.case, before)

    def test_incidental_rendering_change(self):
        def drift(history, query, arm):
            return panel.render(history, query, arm).replace("Archive entry", "Entry", 1)

        with patch.object(wire, "render", drift):
            with self.assertRaisesRegex(ValueError, "reader boundary history"):
                run.trial(self.case, "short", "positional")

    def test_no_normalization_before_projection(self):
        row = run.trial(self.case, "original", "direct")
        with self.assertRaisesRegex(ValueError, "wire round trip"):
            wire.mask(row["full"][0]["message"] + " ", row["path"])

    def test_duplicate_after_renaming_and_reversal(self):
        cases = build.generate(SEED)
        copy = deepcopy(cases[0])
        copy["worlds"].reverse()
        for w in copy["worlds"]:
            w["history"] = wire.rename(w["history"], wire.aliases(w["history"], "short"))
            w["history"]["events"].reverse()
        cases[1] = copy
        with self.assertRaisesRegex(ValueError, "duplicate structure"):
            build.diversity(cases)

    def test_invalid_and_abstention_stay_in_denominator(self):
        refused = '{"status":"abstain","value":null,"events":[],"sources":[]}'
        with patch.object(reader, "read", side_effect=['{"value":"close",', refused, refused]):
            row = run.trial(self.case, "original", "direct")
        summary = run.summarize(run.plan(SEED, {}), [row])
        counts = summary["totals"]["full"]
        self.assertEqual((counts["sides"], counts["invalid"], counts["abstained"]), (2, 1, 1))
        self.assertEqual(counts["ungrounded"], 1)
        self.assertIsNotNone(summary["smallest_failure"])


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name) / "panel"
        cls.revision = {"head": "test"}
        for command in ("generate", "evaluate", "verify"):
            run.execute(command, cls.root, SEED, cls.revision)
        cls.files = {p.name: p.read_bytes() for p in cls.root.iterdir()}

    def reject(self, reason, *, axis="subject", change=None, seed=False):
        files = {k: v for k, v in self.files.items() if k != "complete.json"}
        if seed:
            panel_data = json.loads(files["panel.json"])
            panel_data["seed"] += 1
            files["panel.json"] = run.blob(panel_data)
        else:
            rows = list(map(json.loads, files["results.jsonl"].splitlines()))
            row = next(r for r in rows if r["axis"] == axis and r["width"] == "short")
            change(row)
            files["results.jsonl"] = b"".join(map(run.blob, rows))
        files["complete.json"] = run.receipt(files)
        for name, data in files.items():
            (self.root / name).write_bytes(data)
        with self.assertRaisesRegex(ValueError, reason):
            run.execute("verify", self.root, SEED, self.revision)

    def test_altered_seed(self):
        self.reject("seed mismatch", seed=True)

    def test_resealed_score(self):
        def mutate(row):
            row["scores"]["full"][0]["supported"] = False

        self.reject("score drift", change=mutate)

    def test_swapped_proof_same_action(self):
        def mutate(row):
            first, second = row["full"]
            self.assertEqual(json.loads(first["reply"])["value"], json.loads(second["reply"])["value"])
            first["reply"] = second["reply"]

        self.reject("citation", axis="source", change=mutate)

    def test_missing_side(self):
        self.reject("missing or duplicated side", change=lambda row: row["full"].pop())

    def test_duplicated_side(self):
        def mutate(row):
            row["full"][1] = row["full"][0]

        self.reject("duplicated side", change=mutate)

    def test_residual_alias(self):
        def mutate(row):
            side = row["full"][1]
            side["message"] = side["message"].replace('"e0"', '"x"').replace('"e1"', '"e0"').replace(
                '"x"', '"e1"'
            )

        self.reject("residual alias", axis="target", change=mutate)

    def test_hidden_masked_answer(self):
        def mutate(row):
            row["masked"]["message"] += "\n" + row["full"][0]["reply"]

        self.reject("masked reader boundary", change=mutate)

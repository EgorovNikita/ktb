"""Independent finite oracles and report-level regressions."""

import json
import tempfile
import unittest
from itertools import product
from pathlib import Path

from ktb import __version__, generalize, runner
from review.check_panel import inspect
from review.fixtures import read
from review.panel_bounds import row_bounds, subset, unions


def tally(inputs, answers):
    # Alternating yes/no keys. A reply is a decision with an optional citation.
    expected = [(i % 2 == 0, i) for i in range(len(inputs))]
    actual = [answers[k] for k in inputs]
    exact = [a[0] == b[0] for a, b in zip(actual, expected, strict=True)]
    supported = [a == b for a, b in zip(actual, expected, strict=True)]

    def both(flags):
        return sum(a and b for a, b in zip(flags[::2], flags[1::2], strict=True))

    return {
        "pairs": len(inputs) // 2,
        "queries": len(inputs),
        "distinct_calls": len(set(inputs)),
        "collisions": sum(a == b for a, b in zip(inputs[::2], inputs[1::2], strict=True)),
        "exact": sum(exact),
        "supported": sum(supported),
        "exact_pairs": both(exact),
        "supported_pairs": both(supported),
        "justified_grants": len(inputs) // 2,
        "retained_grants": sum(supported[::2]),
        "false_grants": sum(a[0] is True for a in actual[1::2]),
        "ungrounded_grants": sum(
            a[0] is True and not ok for a, ok in zip(actual, supported, strict=True)
        ),
        "abstentions": sum(a[0] is None for a in actual),
        "rejected_swaps": len(inputs),
    }


class Bounds(unittest.TestCase):
    def test_enumerated_replies_and_input_reuse(self):
        options = [
            (True, 0),
            (False, 1),
            (True, 2),
            (False, 3),
            (True, None),
            (False, None),
            (None, None),
        ]
        seen = set()
        for inputs in product(range(3), repeat=4):
            for answers in product(options, repeat=len(set(inputs))):
                ledger = dict(zip(sorted(set(inputs)), answers, strict=True))
                row = tally(inputs, ledger)
                row_bounds(row, "finite", switch=True)
                subset(tally(inputs[:2], ledger), row, "finite")
                seen.add((row["collisions"], row["distinct_calls"]))
        self.assertIn((1, 2), seen)
        self.assertIn((0, 2), seen)

    def test_true_but_unproved_and_partial_collision(self):
        row = tally([0, 0, 1, 2], [(True, None), (True, 2), (False, 3)])
        self.assertEqual((row["exact"], row["supported"], row["ungrounded_grants"]), (3, 2, 2))
        row_bounds(row, "odd", switch=True)
        for k, v in (
            ("supported_pairs", 2),
            ("ungrounded_grants", 3),
            ("exact_pairs", 0),
            ("distinct_calls", 1),
            ("collisions", 3),
            ("exact", True),
            ("supported", 1.5),
        ):
            with self.assertRaises(ValueError):
                row_bounds({**row, k: v}, k, switch=True)

    def test_partial_stable_and_unchanged_collisions(self):
        r = tally([0, 0, 1, 2], [(True, None), (True, 2), (False, 3)])
        row_bounds(r, "partial", stable=True)
        changed = {
            **r,
            "distinct_calls": 2,
            "collisions": 2,
            "supported": 0,
            "supported_pairs": 0,
            "retained_grants": 0,
            "ungrounded_grants": 1,
        }
        with self.assertRaisesRegex(ValueError, "stable collision"):
            row_bounds(changed, "complete", stable=True)
        unchanged = {**changed, "rejected_swaps": 0, "exact": 2, "supported": 1}
        with self.assertRaisesRegex(ValueError, "unchanged collision"):
            row_bounds(unchanged, "unchanged", incompatible=False)

    def test_partition_and_equal_membership(self):
        groups = {"all": {"queries": 8, "collisions": 0, "distinct_calls": 4}}
        for name in ("left", "same", "right"):
            groups[name] = {"queries": 4, "collisions": 0, "distinct_calls": 2}
        members = {"all": {1, 2}, "left": {1}, "same": {1}, "right": {2}}
        unions(groups, members, "reuse")
        groups["all"]["distinct_calls"] = 5
        with self.assertRaisesRegex(ValueError, "partition"):
            unions(groups, members, "partition")
        groups["all"]["distinct_calls"] = 4
        groups["same"]["distinct_calls"] = 3
        with self.assertRaises(ValueError):
            unions(groups, members, "equal")


class Reports(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.r = json.loads(read("audit-005/report.json"))
        raw = generalize.encode(generalize.freeze())
        self.r.update(
            core=__version__,
            plan=json.loads(raw),
            plan_sha256=runner.digest(raw),
            snapshot=runner.snapshot(),
        )
        (self.folder / "plan.json").write_bytes(raw)
        self.summary = read("audit-005/summary.md")
        self.save()

    def save(self):
        (self.folder / "report.json").write_bytes(json.dumps(self.r).encode())
        (self.folder / "summary.md").write_bytes(self.summary)

    def test_valid_new_aggregate_with_real_duplicate(self):
        # Two distinct pairs within one leaf reuse a dispatch. All containing
        # unions and the global count lose exactly one, with no within-pair collision.
        g = self.r["measurement"]["simulation"]["latest_scoped"]
        for key in (
            "all",
            "as_of",
            "release",
            "familiar",
            "stable",
            "as_of/familiar",
            "as_of/familiar/stable",
            "familiar/stable",
            "as_of/release/familiar/stable",
        ):
            g[key]["distinct_calls"] -= 1
        self.r["calls"]["latest_scoped"] -= 1
        self.summary = b"\r\n".join(
            line[:-3] + b"255" if line.startswith(b"simulation | latest_scoped |") else line
            for line in self.summary.split(b"\n")
        )
        self.save()
        self.assertEqual(inspect(self.folder, current=True)["groups"], 2016)

    def test_current_simulation_disguised_as_private(self):
        self.r.update(mode="private", isolation="PASS")
        del self.r["seed"]
        data = self.r["measurement"]
        self.r["measurement"] = {("fresh" if k == "simulation" else k): v for k, v in data.items()}
        self.summary = generalize.summary(self.r).encode()
        self.save()
        for flags in ({}, {"current": True, "expected_mode": "private"}, {"require_private": True}):
            with self.assertRaisesRegex(ValueError, "unrecognized private"):
                inspect(self.folder, **flags)

    def test_one_sided_exact_on_colliding_stable_leaf(self):
        groups = self.r["measurement"]["simulation"]["constant"]
        for key in (
            "all",
            "as_of",
            "release",
            "familiar",
            "stable",
            "as_of/familiar",
            "as_of/familiar/stable",
            "familiar/stable",
            "as_of/release/familiar/stable",
        ):
            groups[key]["exact_pairs"] -= 1
        self.save()
        with self.assertRaisesRegex(ValueError, "stable collision"):
            inspect(self.folder, current=True)

    def test_six_failures_with_current_source(self):
        for case in range(1, 7):
            r = json.loads(read("audit-005/report.json"))
            self.r["measurement"] = r["measurement"]
            policies = self.r["measurement"]["simulation"]
            stock = policies["stock"]
            self.summary = read("audit-005/summary.md")
            if case == 1:
                for row in stock.values():
                    row["supported_pairs"] = 0
                self.summary = self.summary.replace(b"128/128", b"0/128", 1)
            elif case == 2:
                for row in stock.values():
                    row["retained_grants"] = 0
            elif case == 4:
                self.summary = self.summary.replace(b"256/256", b"255/256", 1)
            else:
                g = policies["latest_scoped"] if case == 6 else stock
                g["as_of"]["distinct_calls"] = {3: 0, 5: 2, 6: 63}[case]
            self.save()
            with self.subTest(case=case), self.assertRaisesRegex(ValueError, "simulation/|summary.md"):
                inspect(self.folder, current=True)

    def test_provenance_duplicate_and_inventory(self):
        with self.assertRaises(ValueError):
            inspect(self.folder, current=True, expected_mode="public")
        path = self.folder / "report.json"
        path.write_bytes(b'{"mode":"audit",' + path.read_bytes()[1:])
        with self.assertRaisesRegex(ValueError, "duplicate key"):
            inspect(self.folder)
        for key, v in (
            ("snapshot", "0" * 64),
            ("adapter_sha256", "x"),
            ("seed", True),
            ("attempts", 1.0),
            ("elapsed_seconds", float("nan")),
            ("calls", {}),
        ):
            prior = self.r[key]
            self.r[key] = v
            self.save()
            with self.assertRaises(ValueError):
                inspect(self.folder)
            self.r[key] = prior
        self.save()
        (self.folder / "extra").touch()
        with self.assertRaisesRegex(ValueError, "inventory"):
            inspect(self.folder)

    def test_stale_markdown_and_reordered_summary(self):
        lines = self.summary.splitlines(keepends=True)
        lines[6], lines[7] = lines[7], lines[6]
        for view in (
            b"".join(lines),
            self.summary[:-1],
            self.summary.replace(b"Local seeded", b"Private"),
        ):
            (self.folder / "summary.md").write_bytes(view)
            with self.assertRaisesRegex(ValueError, "summary.md"):
                inspect(self.folder)

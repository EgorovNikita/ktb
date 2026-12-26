"""Independent expectations for dependency compatibility and finite projections."""

import unittest
from copy import deepcopy
from itertools import product

from ktb.compat import CHAIN, GRAPH, answer, audit, decide, loads, prepare, validate, validate_batch
from ktb.compat.design import ARMS, dataset, history_key, plan, query_keys
from ktb.compat.execute import measure
from ktb.compat.oracle import reference
from ktb.compat.schema import line
from ktb.compat.score import summarize
from ktb.compat.wire import decode, encode


def fact(key, kind, **fields):
    common = dict(id=key, source="log-" + key, kind=kind, since=0, seen=0,
                  project="*" if kind == "requires" else "ink")
    return {**common, **fields}


def edge(i, parent, child, minimum):
    return fact(i, "requires", parent=parent, child=child, minimum=minimum)


def version(i, component, v):
    return fact(i, "version", component=component, version=v)


def history():
    return dict(protocol=CHAIN, facts=[
        edge("r", "studio", "brush", 10), version("a", "studio", 0), version("b", "brush", 2),
        fact("w", "waiver", rule="r", accept=2, since=2, seen=3, until=8),
        fact("x", "revoke", waiver="w", since=4, seen=6),
    ])


def query(day=5, known=6, hidden=(), reviewed=True, **changes):
    return dict(dict(qid="job", project="ink", root="studio", as_of=day, known_at=known,
                     local=dict(reviewed=reviewed, hidden=list(hidden))), **changes)


def expected(status, ids):
    return dict(qid="job", status=status, evidence=sorted(ids), sources=sorted("log-" + i for i in ids))


class Compatibility(unittest.TestCase):
    def assertDecision(self, h, q, status, ids):
        before = line([h, q])
        target = expected(status, ids)
        self.assertEqual(line(decide(h, q)), line(target))
        self.assertEqual(line(reference(h, q)), line(target))
        audit(h, q, target)
        self.assertEqual(line([h, q]), before)

    def test_calendar_and_access(self):
        h = history()
        for day, known, state, ids in (
            (1, 7, "block", "abr"), (2, 2, "block", "abr"), (2, 3, "allow", "abrw"),
            (3, 6, "allow", "abrw"), (4, 5, "allow", "abrw"), (4, 6, "block", "abrwx"),
            (7, 5, "allow", "abrw"), (8, 6, "block", "abr"),
        ):
            self.assertDecision(h, query(day, known), state, ids)
        for q in (query(hidden=["log-x"]), query(reviewed=False), query(hidden=["log-w"])):
            self.assertDecision(h, q, "denied", "")
            self.assertEqual(prepare(h, q), {"qid": "job", "denied": True})
        self.assertDecision(h, query(), "block", "abrwx")
        self.assertDecision(h, query(day=8, hidden=["log-x"]), "block", "abr")
        self.assertDecision(h, query(project="chalk"), "unknown", "r")

    def test_finite_product(self):
        # Exhaust the listed small domain, including absent, repeated and conflicting versions.
        count = 0
        for versions, match, revoked, day, known, mode in product(
            [[], [2], [10], [2, 2], [2, 10]], [True, False], [True, False],
            [1, 2, 4, 8], [2, 3, 5, 6], ["open", "hide-rule", "unreviewed", "hide-waiver"],
        ):
            h = history()
            facts = h["facts"]
            if not revoked:
                facts.pop()
            facts[3]["accept"] = 2 if match else 1
            facts.pop(2)
            facts.extend(version(i, "brush", v) for i, v in zip("bc", versions, strict=False))
            hidden = {"hide-rule": ["log-r"], "hide-waiver": ["log-w"]}.get(mode, [])
            q = query(day, known, hidden, reviewed=mode != "unreviewed")
            self.assertEqual(line(decide(h, q)), line(reference(h, q)))
            count += 1
        self.assertEqual(count, 1280)

    def test_partial_and_reordered(self):
        h = history()
        h["facts"][0]["seen"] = 7
        self.assertDecision(h, query(), "allow", "a")
        self.assertDecision(h, query(known=7), "block", "abrwx")
        h["facts"].pop(1)
        self.assertDecision(h, query(), "unknown", "")
        h["facts"].append(version("c", "brush", 10))
        self.assertDecision(h, query(known=7), "conflict", "bcr")
        self.assertDecision(h, query(known=7, hidden=["log-c"]), "denied", "")
        swapped = dict(h, facts=h["facts"][::-1])
        self.assertEqual(history_key(h), history_key(swapped))
        self.assertNotEqual(encode(h, "full"), encode(swapped, "full"))
        self.assertDecision(swapped, query(known=7), "conflict", "bcr")

    def test_shared_dependency_multiple_causes_and_noise(self):
        h = history()
        h["protocol"] = GRAPH
        rows = h["facts"]
        rows[0]["parent"] = "spray"
        rows += [edge("t", "studio", "spray", 1), edge("u", "studio", "pen", 1),
                 edge("v", "pen", "brush", 3), version("c", "spray", 2), version("d", "pen", 1),
                 edge("o", "else", "extra", 3), version("p", "extra", 0),
                 dict(version("f", "brush", 10), project="chalk")]
        q = query(known=5, hidden=["log-o", "log-p", "log-f"])
        self.assertDecision(h, q, "block", "abcdtuvrw")
        self.assertDecision(h, query(), "block", "abcdtuvrwx")
        self.assertDecision(h, dict(q, root="spray"), "allow", "bcrw")
        self.assertDecision(h, query(root="brush"), "allow", "b")
        rows[7]["minimum"] = 2
        self.assertDecision(h, q, "allow", "abcdtuvrw")
        with self.assertRaises(ValueError):
            validate(dict(h, protocol=CHAIN))

    def test_invalid_is_never_a_business_result(self):
        for i, field, value in (
            (0, "minimum", False), (1, "version", False), (0, "minimum", -1), (2, "version", 1.0),
            (1, "project", "*"), (1, "source", "log-x"), (1, "component", "absent"),
            (3, "rule", "b"), (3, "until", 2), (3, "rule", "missing"), (4, "waiver", "r"),
            (4, "waiver", "missing"), (4, "project", "chalk"), (0, "child", "studio"),
            (1, "id", "r"), (2, "seen", 2**53), (2, "since", None), (0, "source", "test\n"),
            (3, "kind", []), (1, "extra", "name"), (4, "id", "x" * 97),
        ):
            h = history()
            h["facts"][i][field] = value
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "^invalid compatibility input$"):
                decide(h, query(reviewed=False))
        for extra in [edge("j", "brush", "studio", 1), edge("d", "studio", "brush", 2),
                      fact("z", "revoke", waiver="w")]:
            h = history()
            h["facts"].append(extra)
            with self.assertRaises(ValueError):
                validate(h)
        for bad in [dict(history(), protocol="depbridge/2"), {}, dict(history(), local={})]:
            with self.assertRaises(ValueError):
                validate(bad)
        for qs in [[], [query(), query()], [query(reviewed=0)], [query(hidden=["bad"])],
                   [query(hidden=["log-r"] * 2)], [query(root="brush")], [query(extra=0)],
                   [query(day=True)], [query(known=1.5)], [query(project="*")]]:
            with self.assertRaises(ValueError):
                validate_batch(history(), qs)

    def test_lexical(self):
        for raw in [b'{"x":{"a":1,"a":2}}', b'{"a":1,"\\u0061":2}', b'\xff', b'NaN', b'-1',
                    b'4.0', b'1e1', b'9007199254740992', b'"\\uD800"', b'\xef\xbb\xbf{}', b'{}{}']:
            with self.assertRaisesRegex(ValueError, "^invalid compatibility JSON$"):
                loads(raw)

    def test_packet_boundary(self):
        h = history()
        packet = prepare(h, query())
        packet["support"][0]["id"] = "alias"
        self.assertNotIn(b"alias", line(h))
        for bad in [dict(qid="job", denied=1), dict(qid="job", denied=True, support=[]),
                    dict(packet, local={}), dict(packet, root="brush"), dict(packet, support=[{}])]:
            with self.assertRaises(ValueError):
                answer(bad)

    def test_citation_tampering(self):
        h, q = history(), query()
        good = decide(h, q)
        for altered in [dict(good, evidence=good["evidence"][::-1]), dict(good, sources=good["sources"][:-1]),
                        dict(good, evidence=["a", "b", "r", "w", "z"]), dict(good, trace=[]),
                        dict(good, status=False), dict(good, qid="next"), {**good, 0: False},
                        dict(good, evidence=[{"bad"}]), dict(good, sources=[False])]:
            with self.assertRaises(ValueError):
                audit(h, q, altered)
        with self.assertRaises(ValueError):
            audit(h, query(hidden=["log-x"]), good)
        swapped = deepcopy(h)
        swapped["facts"][1]["source"], swapped["facts"][2]["source"] = "log-b", "log-a"
        self.assertEqual(decide(swapped, q), good)
        self.assertNotEqual(line(swapped), line(h))
        self.assertNotEqual(encode(swapped, "full"), encode(h, "full"))

    def test_wire_and_identical_query(self):
        h, q = history(), query()
        for field, mode in [("seen", "no_seen"), ("since", "no_since")]:
            other = deepcopy(h)
            other["facts"][-1][field] = 7
            self.assertEqual(encode(h, mode), encode(other, mode))
            self.assertNotEqual(encode(h, "full"), encode(other, "full"))
            self.assertNotEqual(decide(h, q), decide(other, q))
        frames = encode(h, "full")
        self.assertEqual(line(decode(frames)), line(h))
        for index in range(3):
            with self.assertRaises(ValueError):
                decode([b"{}\n" if i == index else f for i, f in enumerate(frames)])

    def test_block_design_and_recount(self):
        config = plan(211, 613, 1)
        cases = dataset(config)
        self.assertEqual([len(c["history"]["facts"]) for c in cases[:64:8]], list(range(6, 21, 2)))
        q = cases[0]["queries"]
        self.assertFalse(query_keys(cases[0]["history"], q["new"]) &
                         query_keys(cases[0]["history"], q["familiar"]))
        cases = cases[:8]
        trials = list(measure(cases))
        totals = summarize(cases, trials)
        self.assertEqual(len(totals["matrix"]), 28)
        for row in totals["matrix"]:
            self.assertLessEqual(row["correct"], row["ceiling"])
            self.assertEqual(row["witness"] is None, row["sufficient"])
            if row["target"] == "exact":
                self.assertEqual(row["correct"], 8 if row["family"] == "familiar" else
                                 dict(full=8, no_seen=6, no_since=6, final=5)[row["arm"]])
        self.assertEqual({row["arm"] for row in totals["counts"]}, set(ARMS))
        early = {row["arm"]: row["premature_citations"] for row in totals["counts"] if row["family"] == "new"}
        self.assertEqual(early, {"full": 0, "no_seen": 4, "no_since": 4, "final": 10})
        for key in ["index", "message", "restored", "answers", "packet_sha256"]:
            altered = deepcopy(trials[0])
            if key == "index":
                altered[key] = False
            elif key == "message":
                altered[key][1] += " "
            elif key == "restored":
                altered[key]["facts"].reverse()
            elif key == "answers":
                altered[key]["familiar"][0]["sources"][0] = "changed"
            else:
                altered[key]["new"][0] = "0" * 64
            with self.assertRaises(ValueError):
                summarize(cases, [altered, *trials[1:]])
        with self.assertRaises(ValueError):
            summarize(cases, [*trials, False])

    def test_strict_witness_types_after_resealing(self):
        import io
        from contextlib import redirect_stdout
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from controls.recount_compat import recount
        from ktb.compat.study import manifest

        data = dataset(plan(211, 613, 1))
        cases = data[:8] + data[-8:]
        trials = list(measure(cases))
        original = summarize(cases, trials)
        with TemporaryDirectory() as work, redirect_stdout(io.StringIO()):
            folder = Path(work)
            (folder / "cases.jsonl").write_bytes(b"".join(map(line, cases)))
            (folder / "trials.jsonl").write_bytes(b"".join(map(line, trials)))
            (folder / "design.json").write_bytes(line(plan(211, 613, 1)))

            def reseal(report):
                (folder / "summary.json").write_bytes(line(report))
                (folder / "manifest.json").write_bytes(manifest(folder))

            reseal(original)
            recount(folder)
            for field, corrupt in [("cases", [False, 4]), ("cases", [-1, 4]), ("coordinate", False),
                                   ("coordinate", -6), ("coordinate", 6), ("extra", True)]:
                report = deepcopy(original)
                cell = next(r for r in report["matrix"] if r["cohort"] == "base"
                            and r["target"] == "status" and r["arm"] == "no_seen" and r["family"] == "new")
                self.assertEqual(cell["witness"]["cases"], [0, 4])
                self.assertEqual(cell["witness"]["coordinate"], 0)
                cell["witness"][field] = corrupt
                reseal(report)
                with self.subTest(field=field, value=corrupt), self.assertRaises(ValueError):
                    recount(folder)

    def test_worker_workspace_sharing_violation(self):
        from unittest.mock import patch

        from ktb.compat.execute import _workspace

        busy = PermissionError("locked")
        busy.winerror = 32
        with patch("ktb.compat.execute.TemporaryDirectory") as temp, \
                patch("ktb.compat.execute.time.sleep") as sleep:
            cleanup = temp.return_value.cleanup
            cleanup.side_effect = [busy, busy, None]
            with _workspace() as folder:
                self.assertEqual(folder, temp.return_value.name)
            self.assertEqual(cleanup.call_count, 3)
            self.assertEqual(sleep.call_count, 2)
            for error, attempts in [(busy, 6), (PermissionError("unrelated"), 1)]:
                cleanup.reset_mock()
                cleanup.side_effect = error
                with self.assertRaises(PermissionError), _workspace():
                    pass
                self.assertEqual(cleanup.call_count, attempts)

    def test_aborted_replay_closes_workers_before_return(self):
        import os
        import subprocess
        import sys
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from ktb.compat.study import manifest

        config = plan(211, 613, 1)
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            scratch = root / "processes"
            scratch.mkdir()
            plan_path = root / "plan.json"
            plan_path.write_bytes(line(config))
            folder = root / "experiment"
            folder.mkdir()
            (folder / "design.json").write_bytes(line(config))
            (folder / "cases.jsonl").write_bytes(b"".join(map(line, dataset(config))))
            (folder / "trials.jsonl").write_bytes(line({"unexpected": "sensitive"}))
            (folder / "summary.json").write_bytes(line({}))
            (folder / "manifest.json").write_bytes(manifest(folder))
            env = dict(os.environ, TEMP=str(scratch), TMP=str(scratch), TMPDIR=str(scratch))
            result = subprocess.run(
                [sys.executable, "-B", "-m", "ktb.compat", "verify", plan_path, folder],
                env=env, capture_output=True, timeout=60,
            )
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, b"")
            self.assertEqual(result.stderr.splitlines(), [b"FAIL changed trials.jsonl"])
            self.assertEqual(list(scratch.iterdir()), [])

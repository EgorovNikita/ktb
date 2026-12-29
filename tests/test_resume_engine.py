"""Synthetic task histories and portable dependency intake regressions."""

import json
import unittest

from ktb.compat.schema import CHAIN, line
from ktb.resume import trial
from ktb.resume.engine import METHODS, MODES, _detail, _reader
from ktb.resume.strict import solve


def card(**changes):
    return dict(dict(rev=1, stage="approved", owner="jo", source="receipt.α", goal="publish",
                     since=1, seen=1), **changes)


def question(**changes):
    return dict(dict(as_of=4, known_at=4, actor="jo", read=True, act=True, journal={}), **changes)


class TaskTests(unittest.TestCase):
    def test_both_clocks_and_revision_order(self):
        rows = [card(rev=3, since=5, source="later"),
                card(rev=2, stage="executed", seen=6, source="observed"), card(), card()]
        for method in ("target", "full"):
            before = trial(rows, question(), method)
            self.assertEqual(before["answer"], dict(rev=1, stage="approved", goal="publish", owner="jo",
                                                    sources=["receipt.α"], next="prepare"))
            self.assertNotIn("observed", "".join(before["transcript"]))
            after = trial(rows, question(known_at=6), method)
            self.assertEqual(after["answer"], dict(rev=2, stage="executed", goal="publish", owner="jo",
                                                   sources=["observed"], next="stop"))
            self.assertNotIn("later", "".join(after["transcript"]))
            self.assertEqual(trial(rows, question(as_of=5), method)["answer"]["rev"], 3)
            self.assertEqual(trial(rows, question(as_of=0), method)["answer"],
                             dict(rev=None, goal=None, owner=None, sources=[], stage="unknown", next="wait"))

    def test_effect_precedence_and_owner(self):
        for method in METHODS:
            for stage, default in [("proposed", "wait"), ("cancelled", "stop"),
                                   ("executed", "stop"), ("approved", "prepare")]:
                rows = [card(stage=stage)]
                self.assertEqual(trial(rows, question(), method)["answer"]["next"], default)
                for effect, step in [("pending", "reconcile"), ("done", "stop")]:
                    q = question(journal={"publish": effect})
                    self.assertEqual(trial(rows, q, method)["answer"]["next"], step)
            for q in (question(actor="other"), question(act=False)):
                self.assertEqual(trial([card()], q, method)["answer"]["next"], "stop")

    def test_withdrawal_and_link_resolution(self):
        for mode in MODES:
            for method in METHODS:
                trial([card()], question(), method, None, mode)
                q = question(read=False, journal={"publish": "pending", "private": "done"})
                denied = trial([card()], q, method, None, mode)
                self.assertEqual(denied["answer"], dict(rev=None, goal=None, owner=None,
                                                        sources=[], stage="denied", next="stop"))
                self.assertEqual(denied["transcript"], trial([], question(read=False), method,
                                                             None, mode)["transcript"])
                self.assertEqual(denied["requests"], 1)
        request = line({"detail": 1})
        self.assertEqual(_detail([card()], question(read=False), request), {"denied": True})
        self.assertEqual(_detail([card(), card(rev=2)], question(), request), {"gap": True})
        self.assertEqual(_detail([card()], question(), line({"detail": True})), {"gap": True})

    def test_bound_detail_and_visible_only_journal(self):
        q = question(journal={"unrelated": "done"})
        for method in METHODS:
            result = trial([card()], q, method)
            self.assertNotIn("unrelated", "".join(result["transcript"]))
        trace = trial([card()], q)["transcript"]
        _, query, summary, request, response = trace
        self.assertEqual(_reader(query, summary), json.loads(request))
        self.assertIsNone(_reader(query, summary, line(dict(json.loads(response), rev=2))))
        self.assertEqual(_reader(query, summary, line({"denied": True}))["stage"], "denied")

    def test_fixed_snapshot_twins(self):
        tail = [card(rev=i, seen=i, source="later") for i in range(5, 9)]
        left, right = [card()] + tail, [card(source="alternate")] + tail
        for method in ("latest", "handoff"):
            first, second = [trial(rows, question(), method) for rows in (left, right)]
            self.assertEqual(first["transcript"], second["transcript"])
            self.assertIsNone(first["answer"])
            self.assertEqual(first["missing"], ["history"])
        a, b = [trial(rows, question())["answer"] for rows in (left, right)]
        self.assertEqual(a["next"], b["next"])
        self.assertNotEqual(a["sources"], b["sources"])

    def test_budget_and_modes(self):
        for method in METHODS:
            rows, q = [card(source="ω" * 60)], question()
            exact = trial(rows, q, method, None)
            restored = trial(rows, q, method, None, "restore")
            warm = trial(rows, q, method, None, "warm")
            self.assertEqual(exact["transcript"], restored["transcript"])
            self.assertEqual(exact["transcript"][1:], warm["transcript"])
            self.assertEqual(restored["preparation"], exact["preparation"] + exact["storage"])
            self.assertEqual(exact["requests"], 2 if method == "target" else 1)
            self.assertEqual(exact["bytes"], len("".join(exact["transcript"]).encode()))
            self.assertEqual(trial(rows, q, method, exact["bytes"]), exact)
            for limit in (0, 100, exact["bytes"] - 1):
                short = trial(rows, q, method, limit)
                self.assertIsNone(short["answer"])
                self.assertEqual(short["bytes"], len("".join(short["transcript"]).encode()))
                self.assertLessEqual(short["bytes"], limit)
                self.assertEqual(short["missing"][0], "budget")
                if limit == exact["bytes"] - 1:
                    self.assertEqual(json.loads(short["transcript"][-1])["missing"], short["missing"])

    def test_invalid_input_never_becomes_a_business_answer(self):
        for bad in [card(rev=True), card(owner=None), card(since=-1), card(seen=2**53),
                    card(stage="unknown"), card(source=""), card(extra="private"),
                    card(source="conflicting copy"), card(source="\ud800")]:
            with self.assertRaisesRegex(ValueError, "^invalid task input$"):
                trial([card(), bad], question(read=False))
        for bad in [question(read=1), question(as_of=1.0), question(journal={"goal": "absent"})]:
            with self.assertRaises(ValueError):
                trial([], bad)


def dependency(version=4):
    def fact(name, kind, project="demo", **kwargs):
        return dict(id=name, source=f"ref.{name}", since=1, seen=1, project=project, kind=kind, **kwargs)
    return dict(protocol=CHAIN, facts=[
        fact("edge", "requires", "*", parent="editor", child="plugin", minimum=5),
        fact("base", "version", component="editor", version=1),
        fact("extra", "version", component="plugin", version=version),
        fact("exception", "waiver", rule="edge", accept=version, until=12),
        dict(fact("withdrawal", "revoke", waiver="exception"), seen=6),
    ])


def query(name, tick=4, hidden=None):
    return dict(qid=name, root="editor", project="demo", as_of=7, known_at=tick,
                local=dict(reviewed=True, hidden=hidden or []))


class DependencyTests(unittest.TestCase):
    def test_needed_waiver_and_revocation(self):
        queries = line([query("a"), query("b", hidden=["ref.exception"]), query("c", 6),
                        query("d", 6, ["ref.withdrawal"]), query("e", 6)])
        rows = solve(line(dependency()), queries)
        self.assertEqual([x["status"] for x in rows], ["allow", "denied", "block", "denied", "block"])
        self.assertEqual(rows[1], dict(qid="b", status="denied", sources=[], evidence=[]))
        self.assertIn("ref.withdrawal", rows[4]["sources"])
        self.assertEqual(solve(line(dependency()), queries, strict=False), rows)
        for version in (5, 6, 2**53 - 1):
            for row in solve(line(dependency(version)), queries):
                self.assertEqual(row["status"], "allow")
                self.assertEqual(row["evidence"], ["base", "edge", "extra"])
                self.assertEqual(row["sources"], ["ref.base", "ref.edge", "ref.extra"])

    def test_reject_entire_bad_batch(self):
        history = dependency()
        history["facts"].append(dict(history["facts"][3], id="new", source="private", since=13, until=14))
        query_bytes = line([query("q")])
        for raw in [line(history), line(dependency(True)), line(dependency(2**53)), line(dependency(4.0)),
                    line(dependency()).replace(b'"minimum":5', b'"minimum":4,"minimum":5'),
                    line(dict(dependency(), protocol="depgraph/1.0.0"))]:
            with self.assertRaisesRegex(ValueError, "^invalid_input$"):
                solve(raw, query_bytes)
        for other in (query("q"), query("r", True), query("r", hidden=["private"])):
            with self.assertRaisesRegex(ValueError, "^invalid_input$"):
                solve(line(dependency()), line([query("q"), other]))
        self.assertEqual(solve(line(dependency()), b" " + query_bytes)[0]["status"], "allow")

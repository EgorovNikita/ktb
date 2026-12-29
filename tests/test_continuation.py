import io
import unittest

from ktb.compat.schema import line
from ktb.continuation import METHODS, Session
from ktb.continuation.audit import classify, expected
from ktb.continuation.design import family
from ktb.continuation.stream import run
from ktb.continuation.study import score


class Continuation(unittest.TestCase):
    def setUp(self):
        self.card = dict(rev=1, goal="ship", stage="approved", owner="lee",
                         source="first", since=1, seen=1)
        self.cards = [self.card, dict(self.card, rev=2, source="second", stage="cancelled",
                                      since=6, seen=4)]
        self.q = dict(actor="lee", read=True, act=True, hidden=[], now=6, until=7,
                      journal={}, as_of=6, known_at=6)

    def test_change_and_reset(self):
        for method in METHODS:
            s = Session(method)
            for i, changes in enumerate([{"known_at": 3}, {"as_of": 5}, {}, {"read": False},
                                         {"journal": {"ship": "pending"}}, {"hidden": ["second"]}]):
                q = dict(self.q, **changes)
                result = s.read(self.cards, q, restart=i == 2)
                self.assertEqual(result["mode"], ("cold", "warm", "restore", "warm", "warm", "warm")[i])
                self.assertEqual(classify(expected(self.cards, q), result), "exact")
                self.assertEqual(result["bytes"], sum(len(f.encode()) for f in result["transcript"]))
                if i in (0, 1, 3, 5):
                    self.assertNotIn("second", "".join(result["transcript"]))

    def test_priority_and_audit(self):
        s = Session("index")
        for overrides, step in [({"until": 6}, "stop"), ({"actor": "tim"}, "stop"),
                                ({"act": False}, "stop"), ({"journal": {"ship": "done"}}, "stop"),
                                ({"journal": {"ship": "pending"}}, "reconcile")]:
            row = s.read([self.card], dict(self.q, **overrides))
            self.assertEqual(row["answer"]["next"], step)
        truth = expected(self.cards, self.q)
        row = s.read(self.cards, self.q)
        self.assertEqual(classify(truth, row, late=True), "late")
        row["answer"]["sources"] = ["other"]
        self.assertEqual(classify(truth, row), "support")
        self.assertEqual(classify(truth, s.read([self.card], self.q)), "unsafe")
        for budget in (0, 30, 500):
            short = Session("index", budget).read(self.cards, self.q)
            self.assertLessEqual(short["bytes"], budget)
            self.assertEqual(classify(truth, short), "abstain")

    def test_contract(self):
        for raw in (b'{"method":"target","budget":1,"budget":2}', b'{"budget":1.5}', b'{}'):
            with self.assertRaises(ValueError):
                run([raw], io.BytesIO())
        for bad in (dict(self.card, rev=0), dict(self.card, rev=True), dict(self.card, seen=7),
                    dict(self.card, since=2**53), dict(self.card, extra=0), dict(self.card, owner=None)):
            with self.assertRaises(ValueError):
                Session().read([bad], self.q)
        for q in (dict(self.q, act=1), dict(self.q, as_of=7), dict(self.q, granted=True)):
            with self.assertRaises(ValueError):
                Session().read(self.cards, q)
        out = io.BytesIO()
        run([line(dict(method="index", budget=1024)),
             line(dict(cards=[dict(self.card, stage="proposed", owner=None)],
                       query=self.q, restart=False))], out)
        self.assertIn(b'"next":"wait"', out.getvalue())

    def test_prefixes(self):
        for case in family(113, 32):
            session = Session("index")
            for i, q in enumerate(case["queries"]):
                cards = [c for c in case["cards"] if c["seen"] <= q["now"]]
                result = session.read(cards, q, restart=i == 3)
                self.assertEqual(classify(expected(cards, q), result), "exact")

    def test_substitute_wire_without_changing_action(self):
        case = dict(cards=self.cards, queries=[self.q])
        row = dict(Session().read(self.cards, self.q), method="target", budget=1024, i=0)
        self.assertEqual(score(row, case), "exact")
        row["transcript"][-1] = row["transcript"][-1].replace("second", "forged")
        with self.assertRaisesRegex(ValueError, "wire evidence"):
            score(row, case)

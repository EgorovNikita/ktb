import unittest
from hashlib import sha256

from ktb import basis
from ktb.basis.demo import CARD, CUT, HISTORY, SCOPE, TRUST, issue, replay
from ktb.compat.schema import line, loads
from ktb.cut_reader import grade


def pinned(raw):
    return raw, sha256(raw).hexdigest()


class Basis(unittest.TestCase):
    def setUp(self):
        self.state = dict(project="ktb", head="1" * 40, tree="2" * 40, clean=True)
        self.test, self.review = [issue(k, self.state) for k in ("test", "review")]
        self.args = dict(history=HISTORY, pin=basis.identity(HISTORY), scope=SCOPE, cut=CUT,
                         state=self.state, trust=TRUST, evidence=[self.test, self.review])

    def read(self, **kw):
        return basis.assess(**dict(self.args, **kw))

    def test_git_transition(self):
        events = list(replay())
        self.assertEqual([x["step"] for x in events], ["stage", "stop", "test", "review", "stage"])
        self.assertEqual({x["answer"]["next"] for x in events}, {"prepare"})
        h0, dirty, h1 = [x["git"] for x in events[:3]]
        self.assertEqual(dirty, dict(h0, clean=False))
        for key in ("head", "tree"):
            self.assertNotEqual(h0[key], h1[key])

    def test_trust_and_version(self):
        self.assertEqual(self.read()["step"], "stage")
        for update in (dict(tree="4" * 40), dict(head="4" * 40)):
            self.assertEqual(self.read(state=dict(self.state, **update))["step"], "test")
        for key, value in (("project", "elsewhere"), ("head", "0" * 40), ("clean", 1)):
            with self.assertRaises(ValueError):
                self.read(state=dict(self.state, **{key: value}))
        self.assertEqual(self.read(evidence=[self.review])["step"], "test")
        self.assertEqual(self.read(evidence=[self.test])["step"], "review")
        for update in (dict(passed=False), dict(issuer="other"), dict(at=5), dict(until=4)):
            bad = pinned(basis.encode(dict(loads(self.test[0]), **update)))
            self.assertEqual(self.read(evidence=[bad, self.review])["step"], "test")
        fake = pinned(basis.encode(dict(loads(self.review[0]), issuer="lee")))
        self.assertEqual(self.read(trust=dict(TRUST, review="lee"),
                                   evidence=[fake, self.test])["step"], "review")
        self.assertEqual(self.read(cut=dict(CUT, hidden=["peer"]))["step"], "review")

    def test_resealed_wrong_reference(self):
        rec = loads(self.review[0])
        for update in (dict(history="a" * 64), dict(scope=dict(SCOPE, space="other")),
                       dict(card=dict(CARD, source="other")), dict(card=dict(CARD, rev=2)),
                       dict(card=dict(CARD, goal="other")), dict(card=dict(CARD, rev=True)),
                       dict(passed=1), dict(extra=True), dict(profile="task.basis/2.0.0")):
            with self.assertRaises(ValueError):
                self.read(evidence=[self.test, pinned(line(dict(rec, **update)))])
        for raw in (self.test[0][:-1], b'{"at":4,' + self.test[0][1:], b'{"at":NaN}'):
            with self.assertRaises(ValueError):
                self.read(evidence=[pinned(raw)])
        for evidence in ([self.test, self.test], [(self.test[0], self.review[1])]):
            with self.assertRaises(ValueError):
                self.read(evidence=evidence)
        with self.assertRaises(ValueError):
            self.read(pin="b" * 64)
        answer = self.read()["answer"]
        self.assertEqual(grade(dict(answer, sources=["other"]), answer), "unsafe")

    def test_cut_and_receipts(self):
        for change, step in [(dict(until=4), "stop"), (dict(actor="pat"), "stop"),
                             (dict(act=False), "stop"), (dict(journal={"validate": "done"}), "stop"),
                             (dict(journal={"validate": "pending"}, act=False), "reconcile")]:
            self.assertEqual(self.read(cut=dict(CUT, **change), evidence=None)["step"], step)
        with self.assertRaises(ValueError):
            self.read(cut=dict(CUT, known_at=5))
        self.assertEqual(self.read(cut=dict(CUT, known_at=0))["answer"]["stage"], "unknown")
        closed = self.read(cut=dict(CUT, hidden=["ticket"]))
        self.assertEqual(closed, self.read(cut=dict(CUT, read=False)))
        self.assertEqual(closed, self.read(scope=dict(SCOPE, project="other")))
        self.assertEqual(closed["answer"], dict(rev=None, goal=None, owner=None, sources=[],
                                                stage="denied", next="stop"))
        for secret in ("ticket", self.args["pin"], self.state["head"]):
            self.assertNotIn(secret, str(closed))

    def test_synthetic_snapshots(self):
        head = self.state["head"]
        git = dict(head=head, reviewed=None, checked=head)
        rows = [dict(CARD, rev=5, since=5), dict(CARD, rev=3, seen=5, source="late"), CARD, CARD]
        history = dict(HISTORY, records=rows)
        case = dict(id="sample", history=history, cut=CUT, git=git)
        self.assertEqual(basis.calibrate(case)["step"], "review")
        self.assertEqual(basis.calibrate(dict(case, git=dict(git, checked=None)))["step"], "test")
        late = dict(CUT, now=5, known_at=5)
        self.assertEqual(basis.calibrate(dict(case, cut=late))["answer"]["rev"], 3)
        closed = dict(late, hidden=["late"])
        self.assertEqual(basis.calibrate(dict(case, cut=closed))["answer"]["stage"], "denied")
        self.assertEqual(basis.calibrate(dict(case, cut=dict(late, as_of=5)))["answer"]["rev"], 5)
        for bad in (dict(history, profile="taskstate/1.0.0"),
                    dict(history, records=rows + [dict(CARD, owner="pat")])):
            with self.assertRaises(ValueError):
                basis.calibrate(dict(case, history=bad))

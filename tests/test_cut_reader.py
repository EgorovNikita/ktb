import unittest

from ktb import cut_reader as reader
from ktb.compat.schema import line, loads
from ktb.continuation.audit import expected


class Reader(unittest.TestCase):
    def setUp(self):
        self.rows, self.cut = reader.example()

    def text(self, arm="target"):
        return reader.prompt(reader.select(self.rows, self.cut, arm), self.cut, arm)

    def test_decisive_source(self):
        for arm in reader.ARMS:
            text = self.text(arm)
            self.assertIn("elm", text)
            self.assertEqual("sky" in text, arm == "full")
            self.assertNotIn('"next"', text)
            self.rows.reverse()
            self.assertEqual(text, self.text(arm))
        ans = expected(self.rows, self.cut)
        self.assertEqual(ans["next"], "stop")
        self.assertEqual(reader.grade(reader.parse(line(ans)), ans), "exact")
        for fake in (dict(ans, sources=["sky"]), dict(ans, next="prepare")):
            self.assertEqual(reader.grade(reader.parse(line(fake)), ans), "unsafe")
        self.assertEqual(reader.grade(dict(ans, sources=[]), ans), "wrong")

    def test_no_fallback_or_future(self):
        for arm in reader.ARMS:
            self.cut.update(hidden=["elm"])
            self.assertIsNone(self.text(arm))
            self.cut.update(hidden=["ann"])
            self.assertIsNone(self.text(arm))
            self.cut.update(hidden=[], read=False)
            self.assertIsNone(self.text(arm))
            self.cut.update(read=True, as_of=4)
            self.assertNotIn("elm", self.text(arm))
            self.cut.update(as_of=6, known_at=1)
            self.assertNotIn("elm", self.text(arm))
            self.cut.update(known_at=6, hidden=["sky"])
            self.assertNotIn("sky", self.text(arm))
        self.rows.append(dict(self.rows[-1], goal="edited"))
        with self.assertRaises(ValueError):
            self.text()

    def test_receipt_and_constraints(self):
        self.cut.update(journal={"ship": "pending", "unrelated": "done"})
        for arm in reader.ARMS:
            self.assertIn("pending", self.text(arm))
            self.assertNotIn("unrelated", self.text(arm))
        self.assertEqual(expected(self.rows, self.cut)["next"], "reconcile")
        self.cut.update(actor="ann", until=6, journal={})
        self.assertEqual(expected(self.rows, self.cut)["next"], "stop")
        self.rows.clear()
        self.assertIn('"records":[]', self.text())

    def test_meter(self):
        for model in reader.MODELS:
            for cap in reader.CAPS:
                t = "é" * (cap // 2)
                self.assertEqual(loads(reader.request(t, model, cap))["messages"][0]["content"], t)
                self.assertIsNone(reader.request(t + "!", model, cap))
                self.assertIsNone(reader.request(None, model, cap))

    def test_strict_stub(self):
        a = expected(self.rows, self.cut)
        m = reader.MODELS[0]
        obj = dict(model=m, done=True, done_reason="stop",
                   message=dict(role="assistant", content=line(a).decode()))
        self.assertEqual(reader.reply(line(obj), m), a)
        for change in (dict(model="other"), dict(done_reason="length"), dict(done=1),
                       dict(message=dict(obj["message"], thinking="unexpected"))):
            with self.assertRaises(ValueError):
                reader.reply(line(dict(obj, **change)), m)
        for raw in (line(a) + b"{}", b'{"rev":2,' + line(a)[1:], line(dict(a, rev=True)),
                    line(dict(a, rev=2.0)), line(dict(a, extra="x")), line(dict(a, sources="elm")),
                    b"null", b"NaN", b"{}"):
            with self.assertRaises(ValueError):
                reader.parse(raw)

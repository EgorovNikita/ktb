import copy
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from ktb import basis, cut_reader, grid
from ktb.compat.schema import line
from ktb.continuation import METHODS, Session
from ktb.continuation.audit import expected
from ktb.portability import decode, encode, example, identity, publish, receive


class Transfer(unittest.TestCase):
    def test_roundtrip(self):
        h = example()
        pin = identity(h)
        raw = encode(h)
        self.assertEqual(line(decode(raw, pin)), line(h))
        for bad in (raw[:-1], raw.replace(b'"0.1"', b'"0.2"'),
                    raw.replace(b'"rev":1', b'"rev":1,"rev":1'),
                    raw.replace(b'"rev":1', b'"rev":true'),
                    encode(dict(h, records=h["records"][::-1])),
                    encode(dict(h, scope=dict(h["scope"], task="other")))):
            with self.assertRaises(ValueError):
                decode(bad, pin)
        changed = copy.deepcopy(h)
        changed["records"][-1]["source"] = "forged"
        with self.assertRaises(ValueError):
            encode(changed)
        with TemporaryDirectory() as work:
            path = Path(work) / "carrier"
            self.assertEqual(publish(h, path), pin)
            with self.assertRaises(FileExistsError):
                publish(dict(h, records=[]), path)
            self.assertEqual(line(receive(path, pin)), line(h))

    def test_alias(self):
        rows, q = cut_reader.example()
        for method in METHODS:
            client = Session(method, None)
            self.assertEqual(client.read(rows, q)["answer"]["owner"], "ann")
            for key in ("ann", "ship", "elm"):
                policy = dict(q, hidden=[key])
                r = client.read(rows, policy)
                self.assertEqual(r["answer"]["stage"], "denied")
                self.assertEqual(r["answer"], expected(rows, policy))
                self.assertNotIn('"'+key+'"', "".join(r["transcript"]))
            with self.assertRaises(ValueError):
                client.read(rows, dict(q, hidden=["lee"]))

    def test_visible_input_only(self):
        rows, cut = cut_reader.example()
        h = dict(example(), records=rows)
        git = dict(head="a"*40, checked="a"*40, reviewed="b"*40)
        for changes in ({}, dict(actor="ann"), dict(read=False), dict(as_of=0),
                        dict(hidden=["ann"]), dict(journal={"ship": "pending"})):
            case = dict(id="sample", history=h, cut=dict(cut, **changes), git=git)
            for arm in cut_reader.ARMS:
                result = grid.measure(case, arm, 2048)
                self.assertEqual(dict(result["result"], id="sample"), basis.calibrate(case))
                self.assertIsNone(grid.measure(case, arm, result["required"]-1)["result"])

    def test_grid_regressions(self):
        from unittest.mock import patch

        from controls import score_grid
        from ktb.compat.schema import loads

        folder = Path(__file__).resolve().parents[1] / "fixtures" / "return-v1"
        key = list(score_grid.rows(folder / "key.jsonl"))
        self.assertEqual(len(key), 8)
        observations = []
        for case in score_grid.rows(folder / "cases.jsonl"):
            with patch.object(grid, "read", wraps=grid.read) as receive_frame:
                observations.extend(grid.run([case], False))
                for call in receive_frame.call_args_list:
                    raw, = call.args
                    for alias in case["cut"]["hidden"]:
                        self.assertNotIn(line(alias).strip(), raw)
                    if case["id"] in ("maple", "quill"):
                        self.assertEqual(loads(raw), {"denied": True})
        score_grid.score(observations, key)
        with self.assertRaises(ValueError):
            score_grid.score(observations, key, require_peer=True)
        changed = copy.deepcopy(observations)
        rev = changed[0]["result"]["answer"]["rev"]
        changed[0]["result"]["answer"]["rev"] = float(rev)
        with self.assertRaises(ValueError):
            score_grid.score(changed, key)
        with TemporaryDirectory() as work:
            path = Path(work) / "data"
            path.write_bytes(b'{"id":1,"id":1}\n')
            with self.assertRaises(ValueError):
                list(score_grid.rows(path))

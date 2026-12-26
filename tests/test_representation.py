"""Adversarial codec, billing and completion checks."""

import base64
import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from ktb.model import canonical
from ktb.represent import cli, diagnostics, formats, measure
from ktb.represent.formats import CODECS, LIMIT
from ktb.represent.report import dump
from review import recount_006


def sample():
    doc = "00000000-0000-0000-0000-000000000001"
    event = {
        "actor": "owner",
        "subject": "München",
        "attribute": "rôle",
        "kind": "fact",
        "effective": "2024-02-29",
        "recorded": "2024-02-27",
        "until": "2024-03-01",
        "sources": [doc],
    }
    rows = [
        dict(event, key=str(i), value=v)
        for i, v in enumerate([False, "false", 0, "0", 1.0, True, "true"])
    ]
    rows[0]["key"] = "000000000000000000000002"
    rows[1].update(replaces=rows[0]["key"], qualifiers={})
    rows[2]["reason"] = "Line one\nLine two\t|"
    rows[3]["target"] = "0"
    return {"events": rows, "documents": [{"key": doc, "text": "São Paulo\t1\nΔ"}]}


class Codecs(unittest.TestCase):
    def test_isolated_round_trip_and_changed_question(self):
        src = sample()
        expected = canonical(src)
        for c in CODECS.values():
            if not c.lossy:
                self.assertEqual(canonical(c.send(src)[2]), expected)
                c.send({"events": [], "documents": []})
        self.assertEqual(canonical(src), expected)
        # Separate interpreters. Only the history crosses the encoder boundary.
        harness = """import sys,json
from ktb.represent.formats import CODECS
from ktb.model import canonical
data=json.load(sys.stdin)
if sys.argv[1]=='encode':
 print(json.dumps({k:c.send(data)[1] for k,c in CODECS.items()}))
else:
 print(json.dumps({k:canonical(CODECS[k].receive(text)) for k,text in data.items()}))"""

        def call(mode, data):
            return json.loads(
                subprocess.check_output(
                    [sys.executable, "-B", "-c", harness, mode], input=json.dumps(data).encode()
                )
            )

        packets = []
        for op in ("verified", "reason"):
            case = {"query": {"op": op}, "source": src}
            packets.append(call("encode", case["source"]))
        self.assertEqual(*packets)
        decoded = call("decode", packets[0])
        for k, c in CODECS.items():
            self.assertEqual(decoded[k], canonical(formats.project(src, k)) if c.lossy else expected)
            with self.assertRaises((ValueError, TypeError)):
                c.send(case)

    def test_malformed_and_truncated_packets(self):
        src = sample()
        for name, c in CODECS.items():
            text = c.send(src)[1]
            with self.subTest(name=name), self.assertRaises(ValueError):
                c.receive(text[:-3])
        for mode in ("day_rows", "header_rows"):
            c = CODECS[mode]
            data = json.loads(c.encode(src))
            data["events"][0].reverse()
            with self.assertRaises(ValueError):
                c.receive(json.dumps(data, separators=(",", ":"), ensure_ascii=False))
        for bad in (True, -1, 999, "1"):
            matrix = json.loads(formats.positional(src))
            matrix[3][0][1] = bad
            with self.assertRaises(ValueError):
                CODECS["positional"].receive(formats.pack(matrix).decode())
        for bad in ("H-1", "U004", "H01", "U" + str(2**128), "plain"):
            with self.assertRaises(ValueError):
                formats.original_id(bad)
        for key in ("U1", "000000000000000000000000", "0", "ü"):
            self.assertEqual(formats.original_id(formats.digit_id(key)), key)

    def test_binary_limit(self):
        c = CODECS["gzip_6"]
        raw = c.encode(sample())
        with self.assertRaises(ValueError):
            c.receive("%%%")
        for blob in (
            raw[:-4] + (LIMIT + 1).to_bytes(4, "little"),
            raw + raw,
            raw[:-8] + bytes(4) + raw[-4:],
            formats.compressed(b" " * (LIMIT + 1), 6)[:-4] + bytes(4),
        ):
            with self.assertRaises(ValueError):
                c.receive(base64.b64encode(blob).decode())

    def test_omitted_duplicate_and_invalid_date(self):
        for edit in ("duplicate", "date", "field", "key"):
            s = sample()
            row = s["events"][0]
            if edit == "duplicate":
                s["events"].append(row)
            elif edit == "date":
                row["effective"] = "2023-02-29"
            elif edit == "field":
                del row["recorded"]
            else:
                row["key"] = 1
            with self.assertRaises(ValueError):
                CODECS["direct"].receive(canonical(s))
        original = sample()
        altered = deepcopy(original)
        altered["events"].pop()
        self.assertNotEqual(canonical(original), canonical(CODECS["direct"].send(altered)[2]))

    def test_controls(self):
        self.assertEqual(diagnostics.detail()["no_options"]["distinct_inputs"], 1)
        self.assertEqual([diagnostics.masked()[k]["exact"] for k in ("stable", "switch")], [2, 1])


class Verification(unittest.TestCase):
    def test_csv_order_is_independent_of_accumulation(self):
        from ktb.represent.report import csv_bytes

        a = {"panel": "labelled", "wire_bytes": 1, "packets": 1}
        self.assertEqual(csv_bytes([a]), csv_bytes([dict(reversed(list(a.items())))]))

    def test_interruption_refusal_and_new_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "run"
            with (
                patch.object(measure, "measures", side_effect=KeyboardInterrupt),
                self.assertRaises(KeyboardInterrupt),
            ):
                cli.run(out, 416005)
            with self.assertRaises(ValueError):
                recount_006.verify(out)
            with self.assertRaises(FileExistsError):
                cli.run(out, 416005)
            with (
                patch.object(measure, "measures", side_effect=ImportError("missing dependency")),
                self.assertRaises(ImportError),
            ):
                cli.run(Path(tmp) / "another", 416005)

    def test_recount_rejects_resealed_mutations(self):
        # A tiny matched packet. Only the expensive source replay and full-panel
        # rendering are substituted here. Receipts and row checks are real.
        row = {
            "panel": "development",
            "codec": "direct",
            "block": "0",
            "packet": 0,
            "axis": "subject",
            "change": "switch",
            "queries_sha256": "q",
            "source_sha256": "s",
            "labels_sha256": "k",
            "sizes": {"wire_bytes": 23, "payload_o200k_base": 7},
            "outcomes": {},
        }
        spec = cli.plan(416006)
        files = dict.fromkeys(recount_006.FILES, b"ok")
        files.update({"plan.json": dump(spec), "rows.jsonl": dump(row)})
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(recount_006, "rebuild", return_value=[row]),
            patch.object(recount_006, "exports", return_value=files),
        ):
            root = Path(tmp)

            def save(changed):
                for name, raw in changed.items():
                    (root / name).write_bytes(raw)
                (root / "complete.json").write_bytes(cli.receipt(changed))

            save(files)
            recount_006.verify(root)
            for name in ("summary.md", "summary.json", "metrics.csv", "pairs.csv"):
                save({**files, name: b"tampered"})
                with self.assertRaisesRegex(ValueError, name):
                    recount_006.verify(root)
            bad = [b"", dump(row) * 2]
            for k in ("queries_sha256", "source_sha256", "labels_sha256", "change"):
                bad.append(dump({**row, k: "swapped"}))
            for k in row["sizes"]:
                bad.append(dump({**row, "sizes": {**row["sizes"], k: 9}}))
            for blob in bad:
                save({**files, "rows.jsonl": blob})
                with self.assertRaisesRegex(ValueError, "packet"):
                    recount_006.verify(root)

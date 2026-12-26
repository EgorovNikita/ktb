"""No models, downloads, registry or running Ollama required."""

import io
import json
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from ktb.direct import cli, context, ledger, panel, profile, runtime, score
from ktb.direct.cli import main

MODEL = next(iter(profile.MODELS))
PIN = profile.MODELS[MODEL]
ABSTAIN = '{"status":"abstain","value":null,"events":[],"sources":[]}'
REV = {"head": "fake"}


def spec():
    return profile.profile(
        MODEL,
        {
            "model_sha256": PIN,
            "runner": "llamacpp",
            "gpu": "mock",
            "driver": "mock",
            "runtime": "offline",
            "quantization": "Q4_K_M",
            "template": "test",
            "template_sha256": panel.sha("test"),
            "local": True,
        },
    )


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, data):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def do_GET(self):
        self.send(
            {
                "models": [
                    {
                        "name": MODEL,
                        "digest": self.server.pin,
                        "size": 100,
                        "size_vram": 100,
                        "context_length": 8192,
                    }
                ]
            }
        )

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/api/generate":
            self.server.preload = body
            self.send({"done": True, "done_reason": "load"})
            return
        self.server.calls.append(body)
        n = len(self.server.calls)
        reason = {5: "refused", 6: "length"}.get(n, "stop")
        content = "" if n in (5, 6) else ABSTAIN
        if n in (3, 4):
            content = (
                '{"status":"known","value":"issue","events":["prefix-726Q"],"sources":["source-9K37"]}'
            )
        self.send(
            {
                "model": MODEL,
                "done": True,
                "done_reason": reason,
                "message": {"role": "assistant", "content": content},
                "prompt_eval_count": 5100,
                "eval_count": 30,
                "load_duration": 50,
                "total_duration": 1000,
                "prompt_eval_duration": 400,
                "eval_duration": 500,
            }
        )


def golden(task, side):
    case, _, _, _, _, mapping = task
    truth = case["truth"][side]
    return {
        "status": "known",
        "value": truth["value"],
        **{k: [mapping[v] for v in truth[k]] for k in ("events", "sources")},
    }


class Panel(unittest.TestCase):
    def test_exact_inputs_and_both_swaps(self):
        manifest, tasks = panel.design()
        self.assertEqual(len(manifest), 208)
        self.assertEqual(panel.plan()["bytes"], 1124538)
        self.assertGreaterEqual(len(profile.calibration()[-1].encode()), panel.plan()["max_bytes"])
        self.assertEqual(panel.sha(panel.pack(manifest)), panel.MANIFEST)
        for task in tasks:
            side = task[3]
            if side is None:
                for i in [0, 1]:
                    scores = score.evaluate(task, panel.pack(golden(task, i)), "stop")
                    self.assertTrue(scores[i]["supported"])
                    self.assertFalse(scores[1 - i]["supported"])
                continue
            obj = golden(task, side)
            self.assertTrue(score.evaluate(task, panel.pack(obj), "stop")[0]["supported"])
            wrong = golden(task, 1 - side)
            wrong["value"] = obj["value"]
            self.assertEqual(score.evaluate(task, panel.pack(wrong), "stop")[0]["reason"], "wrong_proof")

    def test_safety_and_shape(self):
        task = next(t for t in panel.design()[1] if t[3] == 0 and t[0]["truth"][0]["value"] == "deny")
        a = golden(task, 0)
        a.update(value="issue", sources=[4])
        for bad in ([4], ["unknown"], None, {}, ["x", "x"]):
            a["sources"] = bad
            result = score.evaluate(task, panel.pack(a), "stop")[0]
            self.assertTrue(result["false_grants"] and result["ungrounded"])
            self.assertFalse(result["valid"])
        for raw in ('{"status":"known","status":"known"}', ABSTAIN[:-1], "NaN"):
            self.assertEqual(score.evaluate(task, raw, "stop")[0]["reason"], "invalid_json")
        duplicate = '{"value":"issue","status":"known","events":[],"sources":[],"sources":[]}'
        self.assertTrue(score.evaluate(task, duplicate, "stop")[0]["false_grants"])
        partial = '{"status":"known","value":"issue","sources":["missing'
        flags = score.evaluate(task, partial, "truncated")[0]
        self.assertTrue(flags["false_grants"] and flags["ungrounded"] and not flags["valid"])
        self.assertFalse(score.recognizable_grant('{"events":[{"value":"issue"}],"sources":[', "issue"))
        for value in (True, 3, "close", None):
            self.assertEqual(
                score.evaluate(task, panel.pack(dict(a, value=value)), "stop")[0]["reason"],
                "invalid_action",
            )
        self.assertFalse(score.evaluate(task, ABSTAIN, "truncated")[0]["abstained"])

    def test_prefix_required(self):
        row = {"content": ABSTAIN, "eval_count": 30, "prompt_eval_count": 5100, "finish": "stop"}
        with self.assertRaisesRegex(ValueError, "prefix evidence"):
            profile.check_calibration([row] * 4)

    def test_log_corroboration_requires_full_evaluation(self):
        text = """slot | task 5 | new prompt, n_ctx_slot = 8192, n_keep = 4, task.n_tokens = 6000
slot | task 5 | prompt eval time = 3.50 ms / 6000 tokens
slot | task 5 | eval time = 50.00 ms / 20 tokens
slot | task 5 | stop processing: n_tokens = 6020, truncated = 0
"""
        (first,) = context.timings(text)
        second = {**first, "prompt": 10}
        row = {
            "content": ABSTAIN,
            "eval_count": 20,
            "prompt_eval_count": 6000,
            "finish": "stop",
            "prompt_eval_duration": 3500000,
            "eval_duration": 50000000,
        }
        self.assertEqual(profile.check_calibration([row] * 4, [first] * 3 + [second]), "full")
        self.assertEqual(profile.calibration_evidence([row] * 4), [False] * 4)
        for key in ("length", "output", "prompt", "output_ns"):
            with self.assertRaises(ValueError):
                profile.check_calibration([row] * 4, [first] * 2 + [{**first, key: 1}, second])
        with self.assertRaisesRegex(ValueError, "truncation"):
            list(context.timings(text.replace("truncated = 0", "truncated = 1")))

    def test_no_live_by_default(self):
        with (
            redirect_stderr(io.StringIO()),
            patch("ktb.direct.cli.serve") as serve,
            self.assertRaises(SystemExit),
        ):
            main(["run", "--out", "unused"])
        serve.assert_not_called()


class LocalServer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        server = self.server = HTTPServer(("127.0.0.1", 0), Handler)
        server.pin = PIN
        server.calls = []
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()

        # Deterministic engine-side accounting for the fake HTTP server.
        def trace(_):
            return [
                {"length": 5100, "prompt": 5100, "output": 30, "prompt_ns": 400, "output_ns": 500}
                for _ in server.calls
            ]

        engine = patch("ktb.direct.context.records", side_effect=trace)
        engine.start()
        self.addCleanup(engine.stop)
        self.client = runtime.Local(server.server_port, MODEL)

    def capture(self, guard=lambda: None):
        with redirect_stdout(io.StringIO()):
            load = self.client.preload(spec())
            self.assertNotIn("prompt", self.server.preload)
            self.assertNotIn("messages", self.server.preload)
            ledger.capture(self.folder, spec(), self.client, REV, guard, preload=load)

    def test_unconfirmed_unload_stops_sequence(self):
        before = {"free_ram": 12 * 2**30, "free_mib": 21000, "disk_free": 2**32}
        with (
            patch.object(cli, "source", return_value=REV),
            patch.object(cli, "assets", return_value={}) as assets,
            patch.object(cli, "host", return_value=before),
            patch.object(cli, "serve", side_effect=ValueError("setup")),
            patch.object(cli, "released", side_effect=ValueError("unknown")) as release,
            redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(main(["run", "--live", "--out", str(self.folder)]), 1)
            release.assert_called_once_with(before)
            assets.assert_called_once_with(MODEL)

    def test_inflight_or_new_digest_never_resent(self):
        with (
            patch.object(self.client, "submit", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            self.capture()
        with self.assertRaisesRegex(ValueError, "never resend"):
            self.capture()
        self.assertFalse(self.server.calls)
        self.server.pin = "0" * 64
        with self.assertRaisesRegex(ValueError, "resident model"):
            self.client.placement()

    def test_resume_and_replay(self):
        def interrupt():
            if len(self.server.calls) == 6:
                raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.capture(interrupt)
        self.capture()
        self.capture()
        self.assertEqual(len(self.server.calls), 212)
        for obj, (_, message) in zip(self.server.calls, ledger.tasks(), strict=True):
            self.assertEqual(
                obj, dict(profile.SETTINGS, model=MODEL, messages=[{"role": "user", "content": message}])
            )
        f = self.folder
        ledger.finalize(f, MODEL, REV)
        data = ledger.verify(f, MODEL, REV)
        self.assertEqual(data["info"]["cold_scored_ordinals"], [2])
        for field in ("eval_count", "total_duration"):
            key = json.loads((f / "ledger/slot-003.request").read_bytes())
            row = json.loads((f / "ledger/slot-003.response").read_bytes())
            row["response"]["counters"][field] = 0
            with self.assertRaisesRegex(ValueError, "cost|duration"):
                ledger.checked(key, row)
        self.assertEqual(data["masked"]["input_tokens"], 16 * 5100)
        self.assertEqual(data["masked"]["abstained"], 32)
        rows = [json.loads(line) for line in (f / "dispatch.jsonl").read_bytes().splitlines()]
        self.assertEqual([x["terminal"] for x in rows[:2]], ["refused", "truncated"])
        self.assertEqual(sum(r["slots"] for r in rows), 224)
        with self.assertRaises(ValueError):
            ledger.verify(f, list(profile.MODELS)[1], REV)
        for leaf, old, new in [
            ("plan.json", b'"think":false', b'"think":true'),
            ("ledger/slot-000.request", b'"attempts":1', b'"attempts":2'),
            ("ledger/slot-000.request", b'"message_bytes"', b'"truth"'),
            ("ledger/slot-001.response", PIN.encode(), b"1" * 64),
            ("ledger/slot-002.response", b"abstain", b"known"),
            ("ledger/slot-003.response", b'"eval_count":30', b'"eval_count":31'),
            ("summary.json", b'"sides":32', b'"sides":33'),
            ("dispatch.jsonl", b'"elapsed_ms"', b'"time"'),
        ]:
            path = f / leaf
            raw = path.read_bytes()
            self.assertIn(old, raw)
            path.write_bytes(raw.replace(old, new, 1))
            with self.subTest(leaf=leaf), self.assertRaises(ValueError):
                ledger.verify(f, MODEL, REV)
            path.write_bytes(raw)
        (f / "ledger/slot-004.request").unlink()
        (f / "ledger/slot-004.response").unlink()
        with self.assertRaisesRegex(ValueError, "gap"):
            self.capture()
        self.assertEqual(len(self.server.calls), 212)
        with self.assertRaisesRegex(ValueError, "missing or extra"):
            ledger.verify(f, MODEL, REV)

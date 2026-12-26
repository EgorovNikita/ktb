"""Coordinate message delivery without passing the plan or answer key to workers."""

import os
import subprocess
import sys
import time
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .design import ARMS, FAMILIES
from .schema import line, loads, require
from .wire import encode


@contextmanager
def _workspace():
    directory = TemporaryDirectory()
    try:
        yield directory.name
    finally:
        # Windows can briefly retain the child's cwd after process exit.
        # Retry only sharing violations. Surface persistent cleanup failures.
        for attempt in range(6):
            try:
                directory.cleanup()
                break
            except OSError as exc:
                if getattr(exc, "winerror", None) != 32 or attempt == 5:
                    raise
                time.sleep(0.01 * 2**attempt)


@contextmanager
def _worker(role):
    keep = {"PATH", "SYSTEMROOT", "WINDIR", "LANG", "LC_ALL", "PATHEXT"}
    env = {k: v for k, v in os.environ.items() if k.upper() in keep}
    script = Path(__file__).with_name("worker.py").resolve()
    with _workspace() as work:
        env.update(TMP=work, TEMP=work, TMPDIR=work)
        with subprocess.Popen(
            [sys.executable, "-I", "-B", "-X", "pycache_prefix=" + str(Path(work) / "empty"),
             str(script), role],
            cwd=work, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        ) as process:
            def call(op, value):
                process.stdin.write(line([op, value]))
                process.stdin.flush()
                raw = process.stdout.readline()
                result = loads(raw)
                require(raw == line(result))
                return result

            try:
                yield call
            finally:
                # Early verification failures must also let the child exit on EOF.
                try:
                    process.stdin.close()
                    require(process.wait(timeout=20) == 0)
                except subprocess.TimeoutExpired:
                    raise ValueError("worker timeout") from None
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait()
                require(not process.stdout.read() and not process.stderr.read() and not any(Path(work).iterdir()))


def check_packet(history, query, packet):
    """Guard the read boundary even when checking deliberately lossy variants."""
    require(packet.get("qid") == query["qid"])
    if "denied" in packet:
        require(line(packet) == line({"qid": query["qid"], "denied": True}))
        return
    require(query["local"]["reviewed"] and set(packet) == {"qid", "root", "support"})
    require(packet["root"] == query["root"])
    rows = {r["id"]: r for r in history["facts"]}
    for row in packet["support"]:
        require(line(rows[row["id"]]) == line(row))
        require(row["project"] in ("*", query["project"]))
        require(row["source"] not in query["local"]["hidden"])


def measure(cases):
    """Freeze reader results first. Independent references are calculated later."""
    with _worker("gate") as gate, _worker("answer") as read:
        for index, case in enumerate(cases):
            for arm in ARMS:
                frames = [f.decode() for f in encode(case["history"], arm)]
                restored = gate("receive", frames)
                answers, hashes = {}, {}
                for family in FAMILIES:
                    answers[family], hashes[family] = [], []
                    for query in case["queries"][family]:
                        packet = gate("prepare", query)
                        check_packet(restored, query, packet)
                        hashes[family].append(sha256(line(packet)).hexdigest())
                        answers[family].append(read("read", packet))
                yield dict(index=index, arm=arm, message=frames, restored=restored,
                           answers=answers, packet_sha256=hashes)

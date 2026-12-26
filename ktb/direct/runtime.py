"""Opt-in local runtime. Never contact an existing server or a registry."""

import ctypes
import hashlib
import http.client
import json
import os
import shutil
import socket
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

from .panel import need, pack, sha
from .profile import COUNTERS, MODELS, digest
from .score import decode


def host():
    gpu = subprocess.check_output(
        [
            "nvidia-smi",
            "--query-gpu=name,memory.free,memory.total,driver_version",
            "--format=csv,noheader,nounits",
        ],
        text=True,
    ).strip()
    name, free, total, driver = gpu.split(", ")
    need("RTX 4090" in name, "unexpected device")
    # MEMORYSTATUSEX starts with two DWORDs followed by seven DWORDLONGs.
    memory = (ctypes.c_ulonglong * 8)()
    memory[0] = ctypes.sizeof(memory)
    need(ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)), "RAM inventory")
    return {
        "gpu": name,
        "driver": driver,
        "free_mib": int(free),
        "total_mib": int(total),
        "free_ram": memory[2],
        "total_ram": memory[1],
        "disk_free": shutil.disk_usage(Path.home()).free,
    }


def assets(model):
    base = Path(os.environ.get("OLLAMA_MODELS", Path.home() / ".ollama/models"))
    name, tag = model.split(":")
    raw = (base / "manifests/registry.ollama.ai/library" / name / tag).read_bytes()
    need(digest(raw) == MODELS[model], "different local manifest")
    manifest = decode(raw)
    need(manifest["runner"] == "llamacpp" and manifest["format"] == "gguf", "unexpected backend")
    for layer in [*manifest["layers"], manifest["config"]]:
        path = base / "blobs" / layer["digest"].replace(":", "-")
        need(path.stat().st_size == layer["size"], "layer size changed")
        with path.open("rb") as f:
            need(
                "sha256:" + hashlib.file_digest(f, "sha256").hexdigest() == layer["digest"],
                "layer digest",
            )
    return manifest


class Local:
    def __init__(self, port, model):
        self.port, self.model = port, model

    def api(self, path, body=None, timeout=120):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            conn.request(
                "GET" if body is None else "POST",
                "/api/" + path,
                body,
                {"Content-Type": "application/json"},
            )
            res = conn.getresponse()
            need(res.status == 200, f"local {path} HTTP {res.status}")
            return decode(res.read())
        finally:
            conn.close()

    def inventory(self, before):
        models = self.api("tags")["models"]
        entry = next((x for x in models if x["name"] == self.model), {})
        need(entry.get("digest") == MODELS[self.model], "local digest mismatch")
        show = self.api("show", pack({"model": self.model}).encode())
        need(
            not any(
                x.get(k)
                for x in (entry, show)
                for k in ("remote_model", "remote_host", "system", "messages")
            ),
            "remote model or extra context",
        )
        template = show.get("template", "")
        return {
            "model_sha256": entry["digest"],
            "runtime": self.api("version")["version"],
            "runner": "llamacpp",
            "quantization": show["details"]["quantization_level"],
            "gpu": before["gpu"],
            "driver": before["driver"],
            "template_sha256": sha(template),
            "template": template,
            "parameters": show.get("parameters", ""),
            "local": True,
        }

    def placement(self):
        models = self.api("ps")["models"]
        need(len(models) == 1, "one resident reader required")
        row = models[0]
        need(row["digest"] == MODELS[self.model] and row["name"] == self.model, "resident model changed")
        return {key: row[key] for key in ("digest", "size", "size_vram", "context_length")}

    def preload(self, spec):
        """Load the selected runner without any user tokens before starting a chat."""
        body = {
            "model": self.model,
            "stream": False,
            "keep_alive": spec["settings"]["keep_alive"],
            "options": spec["settings"]["options"],
        }
        start = time.perf_counter_ns()
        obj = self.api("generate", pack(body).encode(), timeout=spec["preload_timeout_s"])
        elapsed = time.perf_counter_ns() - start
        need(
            obj["done"] is True
            and obj["done_reason"] == "load"
            and not obj.get("response")
            and not obj.get("eval_count")
            and not obj.get("prompt_eval_count"),
            "unexpected preload response",
        )
        return {"elapsed_ns": elapsed, "placement": self.placement(), "reason": "load"}

    def submit(self, body, timeout):
        start = time.perf_counter_ns()
        obj = self.api("chat", body, timeout)
        elapsed = time.perf_counter_ns() - start
        message = obj["message"]
        need(
            obj["model"] == self.model and obj["done"] is True and message["role"] == "assistant",
            "incomplete or wrong model response",
        )
        need(
            not message.get("thinking") and not message.get("tool_calls"), "unexpected thinking or tools"
        )
        reason = obj["done_reason"]
        finish = {
            "stop": "stop",
            "length": "truncated",
            "refused": "refused",
            "content_filter": "refused",
        }.get(reason)
        need(finish, "unknown finish reason")
        return {
            "content": message["content"],
            "elapsed_ns": elapsed,
            "finish": finish,
            "reason": reason,
            "counters": {k: obj.get(k) for k in COUNTERS},
        }


@contextmanager
def serve(folder, model):
    """Single child per family. An empty unload command never supplies a prompt."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    client = Local(port, model)
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("OLLAMA_", "LLAMA_"))
        and k.lower() not in ("http_proxy", "https_proxy", "all_proxy")
    }
    env.update(
        OLLAMA_HOST=f"127.0.0.1:{port}",
        OLLAMA_NO_CLOUD="1",
        OLLAMA_LOAD_TIMEOUT="10m",
        OLLAMA_NOPRUNE="1",
        OLLAMA_MAX_LOADED_MODELS="1",
        OLLAMA_NUM_PARALLEL="1",
        OLLAMA_MODELS=str(os.environ.get("OLLAMA_MODELS", Path.home() / ".ollama/models")),
    )
    path = folder / f"server-{time.time_ns()}.log"
    with (
        path.open("xb") as log,
        subprocess.Popen(
            ["ollama", "serve"],
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ) as child,
    ):
        ready = False
        try:
            for _ in range(120):
                need(child.poll() is None, "Ollama exited")
                try:
                    client.api("version", timeout=2)
                except OSError:
                    time.sleep(0.25)
                    continue
                text = path.read_text(errors="replace").lower()
                need(
                    f"listening on 127.0.0.1:{port}" in text
                    and (
                        "ollama_no_cloud:true" in text
                        or "ollama_no_cloud:1" in text
                        or "cloud disabled" in text
                    ),
                    "unconfirmed local server",
                )
                ready = True
                break
            need(ready and not client.api("ps")["models"], "task server unavailable or occupied")
            yield client
        finally:
            if child.poll() is None:
                try:
                    if ready and client.api("ps")["models"]:
                        client.api("generate", json.dumps({"model": model, "keep_alive": 0}).encode())
                        for _ in range(80):
                            if not client.api("ps")["models"]:
                                break
                            time.sleep(0.25)
                        need(not client.api("ps")["models"], "unload failed")
                finally:
                    # A timed-out startup can leave a runner invisible to /api/ps.
                    # Restrict tree termination to the still-running server we own.
                    if child.poll() is None:
                        subprocess.run(
                            ["taskkill", "/PID", str(child.pid), "/T", "/F"],
                            stdout=log,
                            stderr=log,
                            check=True,
                        )
                    child.wait(timeout=15)

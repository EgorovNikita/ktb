"""Fixed reader profiles and synthetic calibration. No network or inference on import."""

import hashlib
import platform
import re
from importlib.metadata import version

from ktb.represent.cli import git

from .panel import PROTOCOL, need, pack, sha
from .score import decode

MODELS = {
    "gemma4:26b": "001e5dafc3c77684c2307ebc6ab8e336e10c9b18eca52acf547d72fc83c3ca8c",
    "qwen3.6:27b": "bcbdbd4bcf86f2c4a56cd1698fb31f9434f7dd99752f71b636c750aaa67a49a5",
}
COUNTERS = (
    "prompt_eval_count",
    "eval_count",
    "prompt_eval_duration",
    "eval_duration",
    "load_duration",
    "total_duration",
)
IDS = {"type": "array", "items": {"type": "string"}}
SCHEMA = {
    "type": "object",
    "properties": {
        "status": {"type": "string"},
        "value": {"type": ["string", "null"]},
        "events": IDS,
        "sources": IDS,
    },
    "required": ["status", "value", "events", "sources"],
    "additionalProperties": False,
}
SETTINGS = {
    "stream": False,
    "think": False,
    "format": SCHEMA,
    "keep_alive": "15m",
    "truncate": False,
    "options": {"temperature": 0, "seed": 416007, "num_ctx": 8192, "num_predict": 384},
}
CACHE = (
    "Single warm runner, fresh chat, automatic prefix reuse allowed. Probe near-identical long prefixes."
)
NAMES = ("gemma", "qwen")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def source():
    need(not git("status", "--porcelain"), "clean checkout required")
    return {
        "head": git("rev-parse", "HEAD"),
        "python": platform.python_version(),
        "dependencies": {k: version(k) for k in ("msgpack", "portable-memory")},
    }


def profile(model, inventory):
    need(
        inventory["model_sha256"] == MODELS[model]
        and inventory["quantization"] == "Q4_K_M"
        and inventory["runner"] == "llamacpp"
        and inventory["local"] is True,
        "model pin or local backend",
    )
    need(
        inventory["runtime"]
        and inventory["gpu"]
        and inventory["driver"]
        and inventory["template_sha256"] == sha(inventory["template"])
        and re.fullmatch("[0-9a-f]{64}", inventory["template_sha256"]),
        "runtime inventory",
    )
    return {
        "protocol": PROTOCOL,
        "model": model,
        "inventory": inventory,
        "settings": SETTINGS,
        "endpoint": "/api/chat",
        "parallel": 1,
        "cache": CACHE,
        "watchdog_s": 3600,
        "preload_timeout_s": 600,
        "timeout_s": 120,
    }


def request(spec, message):
    return pack(
        dict(model=spec["model"], messages=[{"role": "user", "content": message}], **spec["settings"])
    ).encode()


def calibration():
    prefix = (
        "Return one JSON object with fields status, value, events and sources. "
        "Find the active rule for unit X. Use status known and value issue if true or deny if false. "
        "Copy its event key and its document key as one-element arrays in events and sources. "
    )
    first = prefix + "Event trialA, unit X, active rule value true, document paperA."
    second = prefix + (
        "Event trialB, unit X, active rule value false, document paperB. "
        "Event trialC, unit Y, active rule value true, document paperC."
    )
    # Realistic token density, disjoint IDs. The answer depends on the very beginning.
    padding = " ".join(sha(f"record {i}")[:8] + " archive" for i in range(750))
    long = (
        "Event prefix-726Q, unit X, active rule value true, document source-9K37. "
        "Unrelated archive entries follow.\n" + padding + "\n" + prefix
    )
    return [first, second, long + "End 1", long + "End 2"]


def check_calibration(rows, trace=None):
    need(len(rows) == 4, "incomplete calibration")
    for row in rows:
        need(row["finish"] == "stop" and row["eval_count"] < 384, "setup truncation or refusal")
        obj = decode(row["content"])
        need(
            set(obj) == set(SCHEMA["required"])
            and type(obj["status"]) is str
            and (obj["value"] is None or type(obj["value"]) is str)
            and all(
                type(obj[k]) is list and all(type(x) is str for x in obj[k])
                for k in ("events", "sources")
            ),
            "unsupported structure constraint",
        )
    a, b = [row["prompt_eval_count"] for row in rows[-2:]]
    need(3000 < a < 8192 - 384 and b < 8192 - 384, "long context probe outside safe range")
    if trace is None:
        need(all(calibration_evidence(rows)[-2:]), "long input prefix evidence missing")
    else:
        from .context import correlate

        correlate(rows, trace)

    # Same tokenizer and template, identical prefix except final digit. Cached-only
    # counters cannot establish density on subsequent prompts.
    return "full" if a == b else "backend_only"


def calibration_evidence(rows):
    results = []
    for row, letter in zip(rows, "ABDD", strict=True):
        actual = decode(row["content"])
        results.append(
            actual
            == {
                "status": "known",
                "value": "deny" if letter == "B" else "issue",
                "events": ["prefix-726Q" if letter == "D" else "trial" + letter],
                "sources": ["source-9K37" if letter == "D" else "paper" + letter],
            }
        )
    return results

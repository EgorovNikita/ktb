"""Exclusive append-only dispatch slots and deterministic local replay."""

import http.client
import os
import time

from . import context, panel
from .panel import need, pack, sha
from .profile import (
    COUNTERS,
    MODELS,
    calibration,
    calibration_evidence,
    check_calibration,
    digest,
    profile,
    request,
    source,
)
from .score import decode, evaluate


def write(path, data):
    with path.open("xb") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())


def freeze(path, data):
    if path.exists():
        need(path.read_bytes() == data, f"{path.name} changed")
    else:
        write(path, data)


def blob(obj):
    return (pack(obj) + "\n").encode()


def tasks():
    for i, message in enumerate(calibration()):
        yield f"setup-{i}", message
    for i, task in enumerate(panel.design()[1]):
        yield f"slot-{i:03}", task[4]


def ticket(spec, name, message):
    body = request(spec, message)
    return {
        "name": name,
        "attempts": 1,
        "request_sha256": digest(body),
        "request_bytes": len(body),
        "message_sha256": sha(message),
        "message_bytes": len(message.encode()),
        "fingerprint": sha(pack(spec)),
        "model_sha256": MODELS[spec["model"]],
    }


def commit(key, answer, placement):
    return {
        "slot": sha(pack(key)),
        "response": answer,
        "reply_sha256": sha(answer["content"]),
        "placement": placement,
    }


def checked(key, row):
    need("error" not in row, "transport failure, incomplete run")
    answer = row["response"]
    place = row["placement"]
    need(pack(row) == pack(commit(key, answer, place)), "content or slot mismatch")
    need(
        place["digest"] == key["model_sha256"]
        and all(type(place[field]) is int for field in ("context_length", "size", "size_vram"))
        and place["context_length"] == 8192
        and 0 < place["size_vram"] <= place["size"],
        "device or model drift",
    )
    need(
        set(answer) == {"content", "elapsed_ns", "reason", "finish", "counters", "cold"}
        and type(answer["cold"]) is bool
        and type(answer["elapsed_ns"]) is int
        and answer["elapsed_ns"] > 0,
        "wall time",
    )
    need(
        answer["finish"] in ("stop", "refused", "truncated")
        and answer["finish"]
        == {
            "stop": "stop",
            "refused": "refused",
            "content_filter": "refused",
            "length": "truncated",
        }.get(answer["reason"]),
        "unknown finish reason",
    )
    counts = answer["counters"]
    need(
        set(counts) == set(COUNTERS) and all(type(n) is int and n >= 0 for n in counts.values()),
        "missing or invalid runtime counters",
    )
    need(
        0 < counts["prompt_eval_count"] <= 8192 - 384 and counts["eval_count"] <= 384,
        "context/output budget",
    )
    need(not answer["content"] or counts["eval_count"] > 0, "missing generation cost")
    need(
        0 < counts["total_duration"] <= answer["elapsed_ns"] + 1_000_000
        and all(
            counts[field] <= counts["total_duration"]
            for field in ("load_duration", "prompt_eval_duration", "eval_duration")
        ),
        "inconsistent runtime durations",
    )
    return {**answer, **counts}


def open_plan(spec, revision):
    return blob(
        {
            "design": panel.plan(),
            "revision": revision,
            "profile": spec,
            "setup": [sha(m) for m in calibration()],
        }
    )


def check_prefix(folder, slots):
    """Only an intact prefix can resume. Never backfill a hole in a later or sealed run."""
    files = {p.name for p in slots.iterdir()}
    order = [name + "." + suffix for name, _ in tasks() for suffix in ("request", "response")]
    need(files == set(order[: len(files)]), "gap or unexpected file in dispatch history")
    if len(files) % 2:
        raise ValueError(f"{order[len(files) - 1]} in flight or unresolved, never resend")
    if (folder / "end.json").exists() or (folder / "complete.json").exists():
        need(len(files) == len(order), "cannot fill closed capture")
    if len(files) > 2 * len(calibration()):
        need((folder / "start.json").is_file(), "missing scoring start")
    if len(files) < 2 * len(calibration()):
        need(not (folder / "start.json").exists(), "missing setup history")


def setup_revision(folder, spec, revision, raw):
    prior = decode(raw)["revision"]
    need(raw == open_plan(spec, prior), "different plan, source or settings")
    if prior != revision:
        # Only the pre-scoring transport check changed for the initial calibration.
        need(
            prior == {**revision, "head": "a41276f5cddf2e517245e0cd8397a10efcfb39ae"},
            "unknown setup revision",
        )
        if not (folder / "scoring.json").exists():
            need(
                not (folder / "start.json").exists()
                and {p.name for p in (folder / "ledger").iterdir()}
                == {f"setup-{i}.{k}" for i in range(4) for k in ("request", "response")},
                "only completed setup can cross revisions",
            )
    return prior


def scoring_plan(folder, setup, revision, prior, trace):
    check_calibration(setup, trace)
    evidence = {
        "scored_revision": revision,
        "setup_revision": prior,
        "transport": "llama.cpp lengths, timing and truncation flags",
        "setup_trace": trace,
        "setup_sha256": sha(pack(setup)),
    }
    if prior != revision:
        root = folder.parent / "local" / folder.name
        first = sorted(root.glob("server-*.log"))[0].read_bytes()
        need(
            len(list(context.timings(first.decode(errors="replace")))) == 4, "setup must precede scoring"
        )
        evidence["setup_log_sha256"] = digest(first)
    return blob(evidence)


def capture(folder, spec, client, revision, guard, *, preload):
    folder.mkdir(exist_ok=True, parents=True)
    plan_path = folder / "plan.json"
    if not plan_path.exists():
        write(plan_path, open_plan(spec, revision))
    prior = setup_revision(folder, spec, revision, plan_path.read_bytes())
    if not (folder / "load.json").exists():
        write(folder / "load.json", blob(preload))
    slots = folder / "ledger"
    slots.mkdir(exist_ok=True)
    check_prefix(folder, slots)
    setup = []
    cold = True
    for name, message in tasks():
        scored = name.startswith("slot")
        if name == "slot-000":
            proof = scoring_plan(folder, setup, revision, prior, context.records(folder)[:4])
            freeze(folder / "scoring.json", proof)
            need(len(calibration()[-1].encode()) >= panel.plan()["max_bytes"], "short calibration")
            clock = folder / "start.json"
            if not clock.exists():
                write(clock, blob(time.time_ns()))
            start = decode(clock.read_bytes())
        key = ticket(spec, name, message)
        lock = slots / (name + ".request")
        path = slots / (name + ".response")
        if lock.exists():
            need(lock.read_bytes() == blob(key), "different request on resume")
            need(path.exists(), f"{name} in flight or unresolved, never resend")
            row = decode(path.read_bytes())
        else:
            need(not path.exists(), "orphan response")
            guard()
            timeout = spec["timeout_s"]
            if scored:
                remaining = spec["watchdog_s"] - (time.time_ns() - start) / 1e9
                need(0 < remaining <= spec["watchdog_s"], "scoring watchdog expired")
                timeout = min(timeout, remaining)
            write(lock, blob(key))
            try:
                reply = client.submit(request(spec, message), timeout)
                reply["cold"] = cold
                cold = False
                row = commit(key, reply, client.placement())
            except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as exc:
                write(path, blob({"slot": sha(pack(key)), "error": type(exc).__name__}))
                raise
            write(path, blob(row))
            print(name, row["response"]["finish"], flush=True)
        answer = checked(key, row)
        if not scored:
            setup.append(answer)
    if not (folder / "end.json").exists():
        write(folder / "end.json", blob(time.time_ns()))


def replay(folder, model, revision):
    """Read each slot once. Rebuild requests from the public generator, never stored labels."""
    raw = (folder / "plan.json").read_bytes()
    spec = profile(model, decode(raw)["profile"]["inventory"])
    prior = setup_revision(folder, spec, revision, raw)
    slots = folder / "ledger"
    inventory = {name + "." + suffix for name, _ in tasks() for suffix in ("request", "response")}
    need(
        {p.name for p in slots.iterdir()} == inventory
        and all(p.is_file() and not p.is_symlink() for p in slots.iterdir()),
        "missing or extra dispatches",
    )
    inputs = {"plan.json": digest(raw)}
    load_data = (folder / "load.json").read_bytes()
    load = decode(load_data)
    need(
        load["reason"] == "load"
        and type(load["elapsed_ns"]) is int
        and load["elapsed_ns"] > 0
        and load["placement"]["digest"] == MODELS[model]
        and load["placement"]["context_length"] == 8192,
        "unexpected cold load",
    )
    inputs["load.json"] = digest(load_data)
    times = []
    for label in ("start.json", "end.json"):
        data = (folder / label).read_bytes()
        inputs[label] = digest(data)
        times.append(decode(data))
    need(
        all(type(v) is int for v in times) and 0 < times[1] - times[0] <= 3600 * 10**9,
        "scoring duration",
    )
    results, export, setup = [], [], []
    placements = set()
    manifest, prompts = panel.design()
    for name, message in tasks():
        files = []
        for suffix in ("request", "response"):
            leaf = name + "." + suffix
            data = (slots / leaf).read_bytes()
            inputs["ledger/" + leaf] = digest(data)
            files.append(data)
        key = ticket(spec, name, message)
        need(files[0] == blob(key), f"{name} request mismatch")
        row = decode(files[1])
        answer = checked(key, row)
        device = row["placement"]
        placements.add("GPU" if device["size_vram"] == device["size"] else "mixed")
        if name.startswith("setup"):
            setup.append(answer)
            continue
        i = len(results)
        sides = evaluate(prompts[i], answer["content"], answer["finish"])
        terminal = answer["finish"]
        if terminal == "stop":
            terminal = "returned" if all(s["valid"] for s in sides) else "invalid"
        item = {
            "ordinal": i,
            "attempts": 1,
            "mode": "local",
            "slots": len(sides),
            "terminal": terminal,
            "input_tokens": answer["prompt_eval_count"],
            "output_tokens": answer["eval_count"],
            "elapsed_ms": (answer["elapsed_ns"] + 999999) // 1000000,
            "reply_sha256": row["reply_sha256"],
            "model_sha256": key["model_sha256"],
            "message_sha256": key["message_sha256"],
            "fingerprint": key["fingerprint"],
        }
        export.append(item)
        results.append(
            {
                **manifest[i],
                **item,
                "message_bytes": key["message_bytes"],
                "request_bytes": key["request_bytes"],
                "sides": sides,
                "cold": answer["cold"],
                "elapsed_ns": answer["elapsed_ns"],
                **answer["counters"],
            }
        )
    trace = context.records(folder)
    proof = scoring_plan(folder, setup, revision, prior, trace[:4])
    need((folder / "scoring.json").read_bytes() == proof, "setup or scored revision changed")
    inputs["scoring.json"] = digest(proof)
    processed = context.correlate(setup + results, trace)
    inputs["engine_timing_sha256"] = sha(pack(trace))
    for row, count in zip(results, processed[4:], strict=True):
        row["processed_tokens"] = count
    need(len(placements) == 1, "changing device profile")
    need(sum(r["elapsed_ns"] for r in results) <= times[1] - times[0], "inconsistent elapsed times")
    info = {
        "model": model,
        "model_sha256": MODELS[model],
        "fingerprint": export[0]["fingerprint"],
        "placement": placements.pop(),
        "prompt_basis": check_calibration(setup, trace[:4]),
        "setup_revision": prior,
        "cold_scored_ordinals": [r["ordinal"] for r in results if r["cold"]],
        "cold_load_ns": load["elapsed_ns"],
        "warmup_load_ns": setup[0]["load_duration"],
        "calibration_evidence": calibration_evidence(setup),
        "setup_input_tokens": [r["prompt_eval_count"] for r in setup],
        "setup_ns": sum(a["elapsed_ns"] for a in setup),
        "scored_ns": times[1] - times[0],
        "revision": revision,
        "setup_calls": len(setup),
        "runtime": spec["inventory"]["runtime"],
        "template_sha256": spec["inventory"]["template_sha256"],
        "driver": spec["inventory"]["driver"],
        "gpu": spec["inventory"]["gpu"],
    }
    return inputs, results, export, info


def artifacts(folder, model, revision):
    from .report import markdown, summarize

    inputs, results, export, info = replay(folder, model, revision)
    summary = summarize(results, info)
    outputs = {
        "results.jsonl": b"".join(map(blob, results)),
        "dispatch.jsonl": b"".join(map(blob, export)),
        "summary.json": blob(summary),
        "summary.md": markdown(summary).encode(),
        "contrasts.json": blob(summary["contrasts"]),
    }
    outputs["complete.json"] = blob({**inputs, **{k: digest(v) for k, v in outputs.items()}})
    return outputs, summary


def finalize(folder, model, revision):
    outputs, _ = artifacts(folder, model, revision)
    for name, data in outputs.items():
        freeze(folder / name, data)


def verify(folder, model, revision=None):
    outputs, summary = artifacts(folder, model, revision or source())
    for name, expected in outputs.items():
        need((folder / name).read_bytes() == expected, f"{name} differs from replay")
    need(
        {p.name for p in folder.iterdir()}
        == set(outputs) | {"plan.json", "ledger", "start.json", "end.json", "load.json", "scoring.json"},
        "capture inventory",
    )
    return summary

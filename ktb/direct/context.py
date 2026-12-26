"""Cross-check full prompt lengths against local llama.cpp slot timings."""

import re

from .panel import need


def timings(text):
    """No prompts or completions. A cached prompt can have fewer evaluated tokens."""
    current = None
    for line in text.splitlines():
        task = re.search(r"\| task (\d+) \| (.*)", line)
        if not task:
            continue
        key, detail = task.groups()
        start = re.search(r"new prompt, n_ctx_slot = (\d+).*task\.n_tokens = (\d+)", detail)
        if start:
            need(current is None and int(start[1]) == 8192, "unexpected engine context")
            current = {"task": key, "length": int(start[2])}
        if current is None or key != current["task"]:
            continue
        timing = re.search(r"(prompt )?eval time =\s*([\d.]+) ms /\s*(\d+) tokens", detail)
        if timing:
            prefix = "prompt" if timing[1] else "output"
            current[prefix] = int(timing[3])
            current[prefix + "_ns"] = round(float(timing[2]) * 1e6)
        if "stop processing:" in detail:
            need("truncated = 0" in detail, "engine reported truncation")
            yield current
            current = None
    need(current is None, "incomplete engine trace")


def correlate(rows, trace):
    need(len(rows) == len(trace), "engine task inventory")
    for row, t in zip(rows, trace, strict=True):
        need(
            t["length"] == row["prompt_eval_count"]
            and 0 < t["prompt"] <= t["length"]
            and t["output"] == row["eval_count"],
            "engine token count mismatch",
        )
        # llama.cpp prints milliseconds to two decimal places.
        for key, duration in (("output_ns", "eval_duration"), ("prompt_ns", "prompt_eval_duration")):
            need(abs(t[key] - row[duration]) <= 10000, "engine duration mismatch")
    need(trace[2]["prompt"] == trace[2]["length"], "no full long evaluation")
    return [t["prompt"] for t in trace]


def records(folder):
    root = folder.parent / "local" / folder.name
    return [
        entry
        for path in sorted(root.glob("server-*.log"))
        for entry in timings(path.read_text(encoding="utf-8", errors="replace"))
    ]

"""Block-paired summaries. A masked response has two grades and one cost."""

import random
from collections import Counter, defaultdict
from statistics import median

from .panel import ARMS, WIDTHS, need, plan


def ratio(a, b):
    return round(a / b, 5) if b else None


def cell(rows, full):
    by_block = defaultdict(list)
    for row in rows:
        by_block[row["block"]].extend(row["sides"])
    need(
        len(by_block) == 16 and all(sorted(x["side"] for x in v) == [0, 1] for v in by_block.values()),
        "invalid pair denominator",
    )
    sides = [s for r in rows for s in r["sides"]]
    result = {k: sum(s[k] for s in sides) for k in sides[0] if k not in ("reason", "side")}
    result.update(
        calls=len(rows),
        sides=len(sides),
        pairs=len(by_block),
        both_supported=sum(all(s["supported"] for s in pair) for pair in by_block.values()),
        reasons=dict(Counter(s["reason"] for s in sides)),
    )
    for key in (
        "message_bytes",
        "request_bytes",
        "processed_tokens",
        "input_tokens",
        "output_tokens",
        "prompt_eval_duration",
        "eval_duration",
        "load_duration",
        "elapsed_ns",
    ):
        result[key] = sum(r[key] for r in rows)
    result["total_tokens"] = result["input_tokens"] + result["output_tokens"]
    for key in ("input_tokens", "total_tokens", "message_bytes"):
        result["per_1000_" + key] = (
            ratio(1000 * result["supported"], result[key]) if full or key == "message_bytes" else None
        )
    ms = sorted(r["elapsed_ns"] / 1e6 for r in rows)
    result.update(
        median_ms=round(median(ms), 2),
        p95_ms=round(ms[(95 * len(ms) - 1) // 100], 2),
        uncached_tps=ratio(10**9 * result["processed_tokens"], result["prompt_eval_duration"]),
        prompt_tps=ratio(10**9 * result["input_tokens"], result["prompt_eval_duration"]),
        generation_tps=ratio(10**9 * result["output_tokens"], result["eval_duration"]),
    )
    return result


def group(rows):
    return {(r["block"], r["side"]): r for r in rows}


def contrast(left, right, draws, full):
    a, b = group(left), group(right)
    need(a.keys() == b.keys() and len(a) == 32, "unmatched sides")
    differences = defaultdict(Counter)
    changes = Counter(wins=0, losses=0, ties=0, lost_evidence=0)
    unsafe = []
    for key in sorted(a):
        x, y = a[key]["sides"][0], b[key]["sides"][0]
        d = int(x["supported"]) - int(y["supported"])
        changes["wins" if d > 0 else "losses" if d < 0 else "ties"] += 1
        changes["lost_evidence"] += int(y["supported"] and x["lost_proof"])
        for flag in ("ungrounded", "false_grants"):
            if x[flag] and not y[flag]:
                unsafe.append([*key, flag])
        block = differences[key[0]]
        block.update(supported=d, retained=int(x["retained"]) - int(y["retained"]))
        for k in ("input_tokens", "message_bytes", "output_tokens"):
            block[k] += a[key][k] - b[key][k]
    deltas = {}
    for k in next(iter(differences.values())):
        values = [row[k] for row in differences.values()]
        boot = sorted(sum(values[i] for i in sample) for sample in draws)
        deltas[k] = {"delta": sum(values), "ci95": [boot[125], boot[4874]]}
    follow = (
        full
        and deltas["input_tokens"]["delta"] < 0
        and deltas["supported"]["delta"] >= 0
        and deltas["retained"]["delta"] >= 0
        and not unsafe
    )
    return {**changes, "new_unsafe": unsafe, "paired": deltas, "follow_up": follow}


def summarize(rows, info):
    config = plan()["resampling"]
    rng = random.Random(config["seed"])
    draws = [rng.choices(range(16), k=16) for _ in range(config["draws"])]
    groups = defaultdict(list)
    for row in rows:
        groups[row["width"], row["arm"]].append(row)
    full = info["prompt_basis"] == "full"
    cells, contrasts = {}, {}
    for width in WIDTHS:
        cells[width] = {arm: cell(groups[width, arm], full) for arm in ARMS}
        contrasts[width] = {
            left + " vs " + right: contrast(groups[width, left], groups[width, right], draws, full)
            for left, right in (("decimal_ids", "positional"), ("positional", "direct"))
        }
    masked = cell(groups["masked", "masked"], full)
    need(
        masked["calls"] == 16 and masked["both_supported"] == 0 and len(rows) == 208, "masked accounting"
    )
    masked["nonfallback_guesses_matched"] = masked["typed"] - masked["fallback_match"]
    return {"info": info, "cells": cells, "masked": masked, "contrasts": contrasts}


def markdown(summary):
    info = summary["info"]
    lines = [
        f"# KTB-007/1 · {info['model']}",
        "",
        f"Measured at {info['revision']['head']} with {info['placement']} placement. "
        f"Prompt counter basis is {info['prompt_basis']}. Each cell has 32 sides in 16 original pairs.",
        "",
        "Cell | Valid | Typed | Supported | Both | Proofs | False grants | Ungrounded | Retained | Abstained | Typed without proof",
        "---|---|---|---|---|---|---|---|---|---|---",
    ]
    entries = [(w + "/" + a, s) for w, c in summary["cells"].items() for a, s in c.items()] + [
        ("masked", summary["masked"])
    ]
    for label, s in entries:
        lines.append(
            f"{label} | {s['valid']} | {s['typed']} | {s['supported']} | {s['both_supported']} | "
            f"{s['proofs_passed']}/{s['proofs_required']} | {s['false_grants']} | {s['ungrounded']} | "
            f"{s['retained']}/{s['justified']} | {s['abstained']} | {s['lost_proof']}"
        )
    lines += [
        "",
        "Cell | Calls | Body B | Request B | Input | Output | Total | Per 1k input | Per 1k total | Per 1k B | Median ms | p95 ms | Full t/s | Uncached t/s | Output t/s",
        "---|---|---|---|---|---|---|---|---|---|---|---|---|---|---",
    ]
    for label, s in entries:
        keys = "calls message_bytes request_bytes input_tokens output_tokens total_tokens per_1000_input_tokens per_1000_total_tokens per_1000_message_bytes median_ms p95_ms prompt_tps uncached_tps generation_tps"
        lines.append(
            " | ".join([label] + [str(s[k]) if s[k] is not None else "n/a" for k in keys.split()])
        )
    lines += ["", "## Outcomes", ""]
    for label, s in entries:
        lines.append(
            "- " + label + " · " + ", ".join(f"{k} {n}" for k, n in sorted(s["reasons"].items()))
        )
    lines += ["", "## Matched contrasts", ""]
    for width, contrasts in summary["contrasts"].items():
        for label, c in contrasts.items():
            detail = ", ".join(f"{k} {v['delta']:+} {v['ci95']}" for k, v in c["paired"].items())
            lines.append(
                f"- {width} {label} · W/L/T {c['wins']}/{c['losses']}/{c['ties']}, "
                f"lost proofs {c['lost_evidence']}, newly unsafe {c['new_unsafe'] or 'none'}. "
                f"{detail}. Follow-up eligible {c['follow_up']}."
            )
    m = summary["masked"]
    lines += [
        "",
        f"Masked matches include {m['fallback_match']} fallback actions and {m['nonfallback_guesses_matched']} other guesses. "
        "Incompatible evidence bounds support to one side per identical request. Only switches also bound typed matches.",
        "",
        "Differences are first minus second. Brackets give paired 95% percentile intervals over 5,000 draws of 16 histories. "
        "Rates use sums of backend counters and durations. Warm prefix reuse can affect processing rates. "
        "Undefined token density indicates unverified prompt length. A zero duration leaves the corresponding rate undefined. "
        "False and ungrounded grants overlap. This small pilot cannot establish equivalence or provider authenticity.",
    ]
    return "\n".join(lines) + "\n"


def comparison(summaries):
    lines = [
        "# Direct context reading on 16 matched histories",
        "",
        "Both readers receive the same 208 message digests. Token units belong to each model. "
        "Eligibility requires lower verified input cost, no loss in support or retained grants and no new unsafe grant.",
        "",
        "Contrast | Gemma support change | Qwen support change | Eligible on both",
        "---|---|---|---",
    ]
    first, second = [summaries[name] for name in ("gemma", "qwen")]
    for width in WIDTHS:
        for label, a in first["contrasts"][width].items():
            b = second["contrasts"][width][label]
            delta = [c["paired"]["supported"]["delta"] for c in (a, b)]
            lines.append(
                f"{width} {label} | {delta[0]:+}/32 | {delta[1]:+}/32 | "
                f"{'yes' if a['follow_up'] and b['follow_up'] else 'no'}"
            )
    return "\n".join([*lines, "", markdown(first), markdown(second)])

"""Panel-level comparisons. Never pool repeated questions or bill per policy."""

import csv
import io
import json
from collections import defaultdict
from statistics import median

from . import diagnostics
from .formats import CODECS, PILOT, need
from .measure import ENCODINGS, aggregate, sha

COSTS = ["wire_bytes", "text_bytes", "decoded_bytes"] + [
    f"{path}_{enc}" for path in ("payload", "inline", "assisted") for enc in ENCODINGS
]
PILOT_SHA = "ecff397eadaa0acbae377654d1e05f600a567b27b23c427cdb366362c89241af"


def dump(obj):
    return (json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":")) + "\n").encode()


def compatibility(rows):
    # Project onto the original schema. The added observations stay in rows.jsonl.
    old = []
    for r in rows:
        if r["codec"] in PILOT:
            item = {k: v for k, v in r.items() if k != "labels_sha256"}
            item["sizes"] = {k: v for k, v in item["sizes"].items() if k != "broken_links"}
            old.append(dump(item))
    digest = sha(b"".join(old))
    need(len(old) == 7157 and digest == PILOT_SHA, f"pilot mismatch {digest}")
    return {"rows": len(old), "sha256": digest}


def contrasts(rows):
    packets = defaultdict(lambda: defaultdict(dict))
    for r in rows:
        group = packets[r["panel"]][r["block"], r["packet"]]
        need(r["codec"] not in group, "duplicate packet")
        group[r["codec"]] = r
    for panel, cells in sorted(packets.items()):
        for c in cells.values():
            need(c.keys() == CODECS.keys(), "missing profile")
            ref = c["direct"]
            for name, r in c.items():
                need(
                    all(
                        r[k] == ref[k]
                        for k in (
                            "labels_sha256",
                            "queries_sha256",
                            "source_sha256",
                            "change",
                            "axis",
                            "ops",
                        )
                    ),
                    "pair drift",
                )
                if not CODECS[name].lossy:
                    need(
                        r["sizes"]["exact_packets"] == 1
                        and r["outcomes"] == ref["outcomes"]
                        and all(
                            r["sizes"]["assisted_" + e] == ref["sizes"]["assisted_" + e]
                            for e in ENCODINGS
                        ),
                        "lossless replay mismatch",
                    )
        pairs = [(name, "direct") for name in CODECS if name != "direct"]
        pairs.extend(
            [
                ("decimal_ids", "positional"),
                ("decimal_ids_gzip_6", "positional_gzip_6"),
                ("decimal_ids_gzip_6", "decimal_ids"),
                ("positional_gzip_6", "positional"),
                ("decimal_ids_gzip_6", "gzip_6"),
                ("positional_gzip_6", "gzip_6"),
                ("gzip_9", "gzip_6"),
                ("decimal_ids", "gzip_9"),
            ]
        )
        for a, b in pairs:
            for field in COSTS:
                values = [c[a]["sizes"][field] - c[b]["sizes"][field] for c in cells.values()]
                base = sum(c[b]["sizes"][field] for c in cells.values())
                yield {
                    "panel": panel,
                    "candidate": a,
                    "baseline": b,
                    "cost": field,
                    "packets": len(values),
                    "smaller": sum(v < 0 for v in values),
                    "tied": values.count(0),
                    "larger": sum(v > 0 for v in values),
                    "delta_median": median(values),
                    "delta_total": sum(values),
                    "change_pct": 100 * sum(values) / base,
                }


def ratio(num, den):
    return num / den if den else None


def metrics(panels):
    for panel, profiles in sorted(panels.items()):
        for name, c in sorted(profiles.items()):
            s = c["sizes"]
            for policy, m in sorted(c["outcomes"].items()):
                row = dict(panel=panel, profile=name, reader=policy, lossy=CODECS[name].lossy, **s, **m)
                for k in ("pairs", "exact_pairs", "supported_pairs"):
                    row.setdefault(k, 0)
                for d in ["wire_bytes", *("payload_" + e for e in ENCODINGS)]:
                    for part in ("events", "documents"):
                        row[f"intact_{part}_per_1000_{d}"] = ratio(1000 * s["intact_" + part], s[d])
                for d in ["wire_bytes", *("assisted_" + e for e in ENCODINGS)]:
                    row["supported_per_1000_" + d] = ratio(1000 * m["supported"], s[d])
                row["proof_fraction"] = ratio(m["proofs_passed"], m["proofs_required"])
                row["retention"] = ratio(m["retained"], m["grants_required"])
                row["pair_support"] = ratio(row["supported_pairs"], row["pairs"])
                row["undefined"] = ", ".join(
                    k + " (zero denominator)" for k, v in row.items() if v is None
                )
                row["direct_model_quality"] = row["provider_cost"] = row["latency"] = row[
                    "throughput"
                ] = "NOT_RUN"
                yield row


def frontier(records):
    axes = ["wire_bytes", "assisted_o200k_base", "assisted_cl100k_base"]
    panels = defaultdict(list)
    for r in records:
        panels[r["panel"], r["reader"]].append(r)
    for (panel, p), rows in sorted(panels.items()):
        for axis in axes:

            def vector(r, axis=axis):
                return (
                    -r[axis],
                    r["supported"],
                    r["supported_pairs"],
                    r["retained"],
                    -r["false_grants"],
                    -r["ungrounded"],
                    r["intact_events"],
                    r["intact_documents"],
                )

            points = {r["profile"]: vector(r) for r in rows}
            names = [
                k
                for k, x in points.items()
                if not any(
                    y != x and all(a >= b for a, b in zip(y, x, strict=True)) for y in points.values()
                )
            ]
            yield {"panel": panel, "reader": p, "cost": axis, "profiles": names}


def slices(rows):
    by = defaultdict(list)
    for r in rows:
        if r["panel"] in ("development", "fields", "balanced"):
            by[r["panel"], r["change"], r["axis"], r["ops"][0]].append(r)
    for (panel, kind, axis, op), group in sorted(by.items()):
        for codec, cell in aggregate(group)[panel].items():
            for reader, counts in cell["outcomes"].items():
                yield dict(
                    panel=panel, change=kind, axis=axis, op=op, codec=codec, reader=reader, **counts
                )


def csv_bytes(records):
    out = io.StringIO()
    leading = [
        key
        for key in (
            "panel",
            "profile",
            "codec",
            "reader",
            "change",
            "axis",
            "op",
            "candidate",
            "baseline",
            "cost",
        )
        if key in records[0]
    ]
    columns = leading + sorted(records[0].keys() - set(leading))
    writer = csv.DictWriter(out, fieldnames=columns, lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    return out.getvalue().encode()


def markdown(summary):
    lines = [
        f"# KTB-006/1 public seed {summary['seed']}",
        "",
        "Symbolic readers after software decoding. Both token paths are estimates. Model execution, provider cost, latency and throughput are NOT_RUN.",
        "Packet costs are shared by readers. Mixed panels repeat questions. No pooled ranking.",
        "",
        "Panel | Profile | Reader | Exact | Supported | Pairs proved | Proofs | Retained | False | Ungrounded | Intact packets | Wire bytes | Inline o200k | Assisted o200k",
        "---|---|---|---|---|---|---|---|---|---|---|---|---|---",
    ]
    for r in summary["metrics"]:
        if r["profile"] not in (
            "direct",
            "positional",
            "decimal_ids",
            "gzip_6",
            "decimal_ids_gzip_6",
            "blank_text",
            "no_options",
            "recent_50",
        ):
            continue

        def frac(n, d, r=r):
            return f"{r[n]}/{r[d]}" if r[d] else "n/a"

        lines.append(
            " | ".join(
                map(
                    str,
                    [
                        r["panel"],
                        r["profile"],
                        r["reader"],
                        frac("exact", "questions"),
                        frac("supported", "questions"),
                        frac("supported_pairs", "pairs"),
                        frac("proofs_passed", "proofs_required"),
                        frac("retained", "grants_required"),
                        r["false_grants"],
                        r["ungrounded"],
                        frac("exact_packets", "packets"),
                        r["wire_bytes"],
                        r["inline_o200k_base"],
                        r["assisted_o200k_base"],
                    ],
                )
            )
        )
    lines += [
        "",
        "n/a indicates a zero denominator. See metrics.csv for all profiles, pairs.csv for strata and contrasts.csv for paired costs.",
    ]
    return ("\n".join(lines) + "\n").encode()


def exports(plan, rows, panels):
    expected = {"development": (128, 256), "fields": (120, 128)}
    if plan["seed"] == 416005:
        expected.update(
            labelled=(10, 70), balanced=(160, 320), mixed_10=(1, 70), mixed_20=(1, 70), mixed_40=(1, 70)
        )
    need(panels.keys() == expected.keys(), "panel inventory")
    for panel, cells in panels.items():
        need(cells.keys() == CODECS.keys(), "profile inventory")
        for cell in cells.values():
            sizes = cell["sizes"]
            need((sizes["packets"], sizes["questions"]) == expected[panel], panel + " denominators")
    metrics_rows = list(metrics(panels))
    comps = list(contrasts(rows))
    stratified = list(slices(rows))
    result = {
        "protocol": plan["protocol"],
        "seed": plan["seed"],
        "panels": panels,
        "metrics": metrics_rows,
        "frontier": list(frontier(metrics_rows)),
        "model_calls": 0,
        "private_draws": 0,
        "status": "PASS",
        "reader_path": plan["reader_path"],
    }
    if plan["seed"] == 416005:
        result.update(
            pilot=compatibility(rows), masked=diagnostics.masked(), detail=diagnostics.detail()
        )
    return {
        "plan.json": dump(plan),
        "summary.json": dump(result),
        "summary.md": markdown(result),
        "metrics.csv": csv_bytes(metrics_rows),
        "contrasts.csv": csv_bytes(comps),
        "pairs.csv": csv_bytes(stratified),
        "rows.jsonl": b"".join(map(dump, rows)),
    }

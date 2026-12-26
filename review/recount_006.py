"""Rebuild packet accounting from public sources, independent of stored rows and size flags."""

import base64
import json
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import zip_longest

from ktb.model import canonical
from ktb.represent.cli import ROOT, plan, receipt
from ktb.represent.formats import CODECS, DIRECT, need
from ktb.represent.measure import batches, counts, grade
from ktb.represent.report import dump, exports
from review.check_panel import strict

FILES = {
    "plan.json",
    "summary.json",
    "summary.md",
    "metrics.csv",
    "pairs.csv",
    "contrasts.csv",
    "rows.jsonl",
}


def digest(obj):
    return sha256(canonical(obj).encode()).hexdigest()


def rebuild(seed):
    """No writer rows, cache keys, envelope function or reported token counts."""
    messages = {}
    decisions = {}
    for panel, block, axis, change, packets in batches(ROOT, seed):
        for name, codec in CODECS.items():
            for side, (src, labels) in enumerate(packets):
                wire = codec.encode(src)
                payload = base64.b64encode(wire).decode("ascii") if codec.binary else wire.decode()
                obj = codec.receive(payload)
                normalized = canonical(obj)
                qs = [k["query"] for k in labels]
                cost = {
                    "packets": 1,
                    "wire_bytes": len(wire),
                    "text_bytes": len(payload.encode()),
                    "decoded_bytes": len(normalized.encode()),
                    "questions": len(qs),
                    "exact_packets": int(canonical(src) == normalized),
                }
                for field in ("events", "documents"):
                    cost[field] = len(src[field])
                    cost["kept_" + field] = len(obj[field])
                    cost["intact_" + field] = len(
                        set(map(canonical, obj[field])) & set(map(canonical, src[field]))
                    )
                events = {e["key"] for e in obj["events"]}
                docs = {d["key"] for d in obj["documents"]}
                cost["broken_links"] = sum(
                    len([k for k in e["sources"] if k not in docs])
                    + sum(k in e and e[k] not in events for k in ("target", "replaces"))
                    for e in obj["events"]
                )
                key = (panel, digest(src), digest(obj), digest(labels))
                if key not in decisions:
                    decisions[key] = grade(src, obj, labels, panel != "labelled")
                for path, legend, text in (
                    ("payload", None, payload),
                    ("inline", codec.legend, payload),
                    ("assisted", DIRECT, normalized),
                ):
                    if legend:
                        text = "\n".join(
                            [
                                "Answer each query using only the supplied history. Return typed status, value, event IDs and source IDs.",
                                legend,
                                "History",
                                text,
                                "Queries",
                                canonical(qs),
                            ]
                        )
                    messages.setdefault(text, []).append((cost, path))
                yield {
                    "panel": panel,
                    "block": block,
                    "axis": axis,
                    "change": change,
                    "packet": side,
                    "codec": name,
                    "source_sha256": key[1],
                    "restored_sha256": key[2],
                    "labels_sha256": key[3],
                    "wire_sha256": sha256(wire).hexdigest(),
                    "queries_sha256": digest(qs),
                    "ops": [q["op"] for q in qs],
                    "sizes": cost,
                    "outcomes": decisions[key],
                }
    # Sorted input order also exercises a different tokenizer batch assignment.
    ordered = sorted(messages)
    for enc, values in counts(ordered).items():
        for text, num in zip(ordered, values, strict=True):
            for target, path in messages[text]:
                target[path + "_" + enc] = num


def recount(rows):
    panels = {}
    pairs = defaultdict(list)
    for r in rows:
        cell = panels.setdefault(r["panel"], {}).setdefault(
            r["codec"], {"sizes": Counter(), "outcomes": {}}
        )
        cell["sizes"].update(r["sizes"])
        for policy, items in r["outcomes"].items():
            sums = cell["outcomes"].setdefault(policy, Counter())
            for a in items:
                sums.update({k: v for k, v in a.items() if k != "answer_hash"})
                if r["panel"] in ("balanced", "development", "fields"):
                    pairs[r["panel"], r["codec"], policy, r["block"]].append(a)
    for (panel, name, policy, _), answers in pairs.items():
        need(len(answers) == 2, "pair denominator")
        counter = panels[panel][name]["outcomes"][policy]
        counter["pairs"] += 1
        for field in ("exact", "supported"):
            counter[field + "_pairs"] += int(sum(a[field] for a in answers) == 2)
    return panels


def compare(rows, raw):
    for i, (r, line) in enumerate(zip_longest(rows, raw.splitlines()), 1):
        need(r is not None and line is not None, f"packet inventory at {i}")
        got = json.loads(line, object_pairs_hook=strict)
        need(dump(got) == dump(r), f"packet {i} {r['panel']}/{r['codec']} differs from replay")


def snapshot(out):
    need(
        {p.name for p in out.iterdir()} == FILES | {"complete.json"}
        and all(p.is_file() and not p.is_symlink() for p in out.iterdir()),
        "incomplete run inventory",
    )
    raw = {name: (out / name).read_bytes() for name in FILES}
    need(receipt(raw) == (out / "complete.json").read_bytes(), "completion receipt")
    seed = json.loads(raw["plan.json"], object_pairs_hook=strict)["seed"]
    need(type(seed) is int and seed in (416005, 416006), "unknown seed")
    spec = plan(seed, out)
    need(dump(spec) == raw["plan.json"], "different revision, environment or protocol")
    return spec, raw


def verified_snapshot(spec, raw):
    rows = list(rebuild(spec["seed"]))
    compare(rows, raw["rows.jsonl"])
    expected = exports(spec, rows, recount(rows))
    for name in sorted(FILES):
        need(raw[name] == expected[name], f"{name}: mismatch against source recount")
    return json.loads(expected["summary.json"])["panels"]


def verify(out):
    return verified_snapshot(*snapshot(out))

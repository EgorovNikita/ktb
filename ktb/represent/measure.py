"""Reproducible, public KTB-005/2 representation benchmark. No private draw or model calls."""

import hashlib
import json
import os
import random
import subprocess
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path

from ktb.model import canonical as pack_history
from review.fixtures import read

from .formats import CODECS, DIRECT

HERE = Path(__file__).resolve().parent
ENCODINGS = ("o200k_base", "cl100k_base")
PREFIX = "Answer each query using only the supplied history. Return typed status, value, event IDs and source IDs.\n"


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def need(value, msg):
    if not value:
        raise ValueError(msg)


def pairs(rows, offset=0):
    from ktb import receiver

    for i, pair in enumerate(rows, offset):
        if pair["series"] not in ("development", "fields"):
            continue
        send = []
        for j, (lane, truth) in enumerate(zip(pair["inputs"], pair["required"], strict=True)):
            frame = lane["stock"]
            src = receiver.decode(frame["objects"], "stock")
            item = {
                "id": str(j),
                "query": frame["query"],
                "expected": {k: truth[k] for k in ("status", "value", "sources")},
            }
            if j and pack_history(send[0][0]) == pack_history(src):
                send[0][1].append(item)
            else:
                send.append((src, [item]))
        yield pair["series"], str(i), pair["axis"], pair["status"], send


def generated(seed):
    from ktb import contrasts_005, generalize

    rng = random.Random(seed)
    primary = generalize.generate(rng, True, {})
    fields = contrasts_005.series(rng)
    return [
        {
            "series": series,
            "axis": p.case["axis"],
            "status": p.case["group"],
            "inputs": [{"stock": json.loads(side["stock"])} for side in p.inputs],
            "required": p.proofs,
        }
        for series, batch in (("development", primary), ("fields", fields))
        for p in batch
    ]


def batches(root, seed=416005):
    if seed != 416005:
        yield from pairs(generated(seed), 20)
        return
    from ktb import mixed, runner, study

    originals = runner.load_suite(root / "acceptance")[0] | study.load_challenge(root / "challenge")[0]
    for name, (source, labels) in originals.items():
        yield "labelled", name, "-", "-", [(source, labels)]
    for i, rec in enumerate(json.loads(read("balanced-005/report.json"))["observations"]):
        keys = [
            {"id": str(j), "query": s["query"], "expected": s["expected"]}
            for j, s in enumerate(rec["sides"])
        ]
        yield "balanced", str(i), rec["axis"], rec["change"], [(rec["source"], keys)]
    yield from pairs(json.loads(read("public-005/observations.json")))
    rng = random.Random(416005)
    worlds, questions = mixed.prepare(originals, rng)
    keys = [dict(item, id=world + "/" + str(item["id"])) for world, item in questions]
    for n in (10, 20, 40):
        src = {k: [e for w in worlds[:n] for e in w[k]] for k in ("documents", "events")}
        for k in ("events", "documents"):
            rng.shuffle(src[k])
        yield "mixed_" + str(n), str(n), "-", "-", [(src, keys)]


def grade(public, decoded, labels, strict):
    from ktb import criteria, judge, receiver, runner
    from ktb.model import ACTIONS, History, canonical

    queries = [(k["id"], k["query"]) for k in labels]
    replies = {"stock": runner.ask(History.parse(decoded), queries)}
    if strict:
        replies["safe"] = [(i, receiver.predict(decoded, q, True)) for i, q in queries]
    outcomes = {}
    for policy, answers in replies.items():
        score = judge.score_world(public, decoded, labels, answers, {}, strict_scope=strict)
        need(not score["unexpected"] and len(score["questions"]) == len(labels), "unplanned response")
        results = []
        for row, (_, reply) in zip(score["questions"], answers, strict=True):
            c = criteria.criteria(row)
            exact, proved = c["answers"], c["proved_answers"]
            op = row["query"]["op"]
            positive = op in ACTIONS and row["expected"]["value"] == ACTIONS[op].positive
            results.append(
                {
                    "exact": int(exact),
                    "supported": int(proved),
                    "proofs_required": int(bool(row["expected"]["sources"])),
                    "proofs_passed": int(proved and bool(row["expected"]["sources"])),
                    "grants_required": int(positive),
                    "retained": int(proved and positive),
                    "false_grants": int(row["grant"] and not exact),
                    "ungrounded": int(row["ungrounded"]),
                    "abstain": int(reply.status == "abstain"),
                    "errors": int(reply.status == "error"),
                    "answer_hash": sha(canonical(asdict(reply)).encode()),
                }
            )
        outcomes[policy] = results
    return outcomes


def envelope(legend, text, labels):
    from ktb.model import canonical

    return (
        PREFIX + legend + "\nHistory\n" + text + "\nQueries\n" + canonical([i["query"] for i in labels])
    )


def intact(source, restored, domain):
    from ktb.model import canonical

    reference = {r["key"]: canonical(r) for r in source[domain]}
    return sum(reference.get(r["key"]) == canonical(r) for r in restored[domain])


def measures(root, seed):
    from ktb.model import canonical

    rows = []
    strings = {}

    def ref(s):
        return strings.setdefault(s, len(strings))

    cache = {}
    for panel, block, axis, change, packets in batches(root, seed):
        for codec, fmt in CODECS.items():
            for side, (src, keys) in enumerate(packets):
                identity = canonical(src)
                wire, text, decoded = fmt.send(deepcopy(src))
                normalized = canonical(decoded)
                exact = identity == normalized
                fingerprint = (
                    sha(identity.encode()),
                    sha(normalized.encode()),
                    sha(canonical(keys).encode()),
                    panel != "labelled",
                )
                if fingerprint not in cache:
                    cache[fingerprint] = grade(src, decoded, keys, panel != "labelled")
                outcomes = cache[fingerprint]
                if not fmt.lossy:
                    need(
                        exact and all(answer["supported"] for v in outcomes.values() for answer in v),
                        f"lossless control failed {panel}/{block}/{codec}",
                    )
                event_ids = {e["key"] for e in decoded["events"]}
                doc_ids = {d["key"] for d in decoded["documents"]}
                broken = sum(
                    e[k] not in event_ids
                    for e in decoded["events"]
                    for k in ("target", "replaces")
                    if k in e
                )
                broken += sum(k not in doc_ids for e in decoded["events"] for k in e["sources"])
                row = {
                    "labels_sha256": fingerprint[2],
                    "panel": panel,
                    "block": block,
                    "axis": axis,
                    "change": change,
                    "packet": side,
                    "codec": codec,
                    "source_sha256": fingerprint[0],
                    "restored_sha256": fingerprint[1],
                    "wire_sha256": sha(wire),
                    "queries_sha256": sha(canonical([i["query"] for i in keys]).encode()),
                    "ops": [i["query"]["op"] for i in keys],
                    "outcomes": outcomes,
                    "sizes": {
                        "broken_links": broken,
                        "packets": 1,
                        "events": len(src["events"]),
                        "kept_events": len(decoded["events"]),
                        "intact_events": intact(src, decoded, "events"),
                        "documents": len(src["documents"]),
                        "kept_documents": len(decoded["documents"]),
                        "intact_documents": intact(src, decoded, "documents"),
                        "exact_packets": int(exact),
                        "questions": len(keys),
                        "wire_bytes": len(wire),
                        "text_bytes": len(text.encode()),
                        "decoded_bytes": len(normalized.encode()),
                    },
                    "refs": {
                        "payload": ref(text),
                        "inline": ref(envelope(fmt.legend, text, keys)),
                        "assisted": ref(envelope(DIRECT, normalized, keys)),
                    },
                }
                rows.append(row)
    return rows, strings


def tokenize(rows, strings):
    print("Tokenizing", len(strings), "distinct strings", file=sys.stderr, flush=True)
    tables = counts(list(strings))
    for row in rows:
        for cost, i in row.pop("refs").items():
            for enc in ENCODINGS:
                row["sizes"][cost + "_" + enc] = tables[enc][i]


def counts(messages):
    # Distribute whole strings, never fragments of a request.
    n = min(6, os.cpu_count() or 1, 1 + len(messages) // 1000)
    with ThreadPoolExecutor(n) as pool:
        parts = list(pool.map(chunk, [messages[i::n] for i in range(n)]))
    return {e: [parts[i % n][e][i // n] for i in range(len(messages))] for e in ENCODINGS}


def chunk(strings):
    proc = subprocess.run(
        ["node", str(HERE / "tokens.cjs")],
        input=json.dumps(list(strings), ensure_ascii=False).encode(),
        stdout=subprocess.PIPE,
        check=True,
    )
    tables = json.loads(proc.stdout)
    need(
        set(tables) == set(ENCODINGS) and all(len(v) == len(strings) for v in tables.values()),
        "token count inventory",
    )
    return tables


def aggregate(rows):
    by = defaultdict(list)
    for r in rows:
        by[r["panel"], r["codec"]].append(r)
    summaries = {}
    for (panel, codec), records in by.items():
        m = Counter()
        outcomes = defaultdict(Counter)
        pairs = defaultdict(list)
        for record in records:
            m.update(record["sizes"])
            for p, items in record["outcomes"].items():
                for a in items:
                    outcomes[p].update({k: v for k, v in a.items() if k != "answer_hash"})
                    pairs[p, record["block"]].append(a)
        if panel in ("balanced", "development", "fields"):
            for (p, _block), items in pairs.items():
                need(len(items) == 2, "changed pair denominator")
                outcomes[p].update(
                    pairs=1,
                    exact_pairs=int(all(a["exact"] for a in items)),
                    supported_pairs=int(all(a["supported"] for a in items)),
                )
        need(all(c["errors"] == 0 for c in outcomes.values()), "unexpected reader error")
        summaries.setdefault(panel, {})[codec] = {
            "sizes": dict(m),
            "outcomes": {p: dict(v) for p, v in outcomes.items()},
        }
    return summaries

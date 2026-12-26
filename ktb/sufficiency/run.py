"""Dispatch once per distinct visible string. Rebuild all evidence for verification."""

from collections import Counter
from hashlib import sha256
from itertools import product

from ktb.direct.panel import ARMS, WIDTHS, need, pack
from ktb.direct.score import decode

from . import judge, measure, wire
from .design import DAYS, MODES, generate


def line(item):
    return (pack(item) + "\n").encode()


def seal(files):
    return line({k: sha256(v).hexdigest() for k, v in files.items()})


def evaluate(cases, queries, requests, width, arm, mode):
    cache, results, predictions, scores = {}, [], [], Counter()
    for i, case in enumerate(cases):
        transfer, mapping = judge.checked(case["history"], width, arm, mode)
        if transfer not in cache:
            replies = {
                d: {p: wire.read(transfer + text) for p, text in tasks.items()}
                for d, tasks in requests.items()
            }
            cache[transfer] = replies, wire.recover(transfer, width, arm)
        replies, restored = cache[transfer]
        actual, grades = {}, {}
        for day in DAYS:
            actual[day], grades[day] = judge.grade(case, queries[day], day, mapping, replies[day])
            scores.update(grades[day])
        predictions.append({"history": restored, "truth": actual})
        results.append(
            {
                "index": i,
                "format": f"{width}/{arm}",
                "projection": mode,
                "transfer": transfer,
                "restored": restored,
                "replies": replies,
                "scores": grades,
            }
        )
    totals = dict(
        format=f"{width}/{arm}",
        projection=mode,
        unique_transfers=len(cache),
        grades=len(cases) * len(DAYS),
        **scores,
    )
    return results, predictions, totals


def artifacts():
    cases, queries = generate()
    requests = judge.instructions(queries)
    gold = measure.vectors(cases)
    matrix, statistics, classes, transfers = [], [], [], {}
    trials = bytearray()
    for mode in MODES:
        reference = measure.canonical(cases, mode)
        # Independent check of the declared earliest-day policy, even for
        # insufficient cells. These expectations never enter the reader.
        expected = [None] * len(cases)
        for group in reference:
            first = min(group, key=lambda i: cases[i]["history"]["events"][0]["recorded"])
            for i in group:
                expected[i] = cases[first]
        compare = pack(expected)
        for width, arm in product(WIDTHS, ARMS):
            rows, predictions, totals = evaluate(cases, queries, requests, width, arm, mode)
            statistics.append(totals)
            messages = [row["transfer"] for row in rows]
            groups = measure.partition(text.encode() for text in messages)
            need(groups == reference, "visible partition differs from logical partition")
            metrics, sizes = measure.analyze(mode, groups, gold, measure.vectors(predictions))
            if (width, arm) == ("original", "direct"):
                transfers[mode] = messages
                matrix.extend(metrics)
                classes.append({"projection": mode, "groups": groups, "counts": sizes})
            need(pack(predictions) == compare, "decoded history or replies differ from policy")
            for row in rows:
                trials.extend(line(row))
    costs, ledger = measure.costs(transfers, requests, matrix)
    summary = {"protocol": "KTB-009/1", "matrix": matrix, "scores": statistics, "costs": costs}
    files = {
        "cases.jsonl": b"".join(map(line, cases)),
        "requests.json": line(requests),
        "trials.jsonl": bytes(trials),
        "classes.json": line(classes),
        "costs.json": line(ledger),
        "summary.json": line(summary),
    }
    return dict(files, **{"complete.json": seal(files)})


def compare_saved(folder, expected):
    need({f.name for f in folder.iterdir()} == set(expected), "file inventory")
    for name, blob in expected.items():
        file = folder / name
        need(file.is_file() and not file.is_symlink() and file.read_bytes() == blob, "changed " + name)


def execute(command, folder):
    if command == "run":
        folder.mkdir(parents=True, exist_ok=False)
    else:
        need(command == "verify" and folder.is_dir(), "missing evidence")
    expected = artifacts()
    if command == "run":
        for name, blob in expected.items():
            with (folder / name).open("xb") as file:
                file.write(blob)
    compare_saved(folder, expected)
    return decode(expected["summary.json"])

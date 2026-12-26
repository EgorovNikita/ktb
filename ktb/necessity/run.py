"""Score immutable replies on the original histories and replay from a public seed."""

from collections import Counter
from dataclasses import asdict
from hashlib import sha256
from itertools import product

from ktb.direct.panel import ARMS, WIDTHS, need, pack
from ktb.direct.score import decode, side_score
from ktb.model import History
from ktb.reader import answer

from . import reader
from .build import AXES, generate
from .wire import aliases, project, prompts

PROTOCOL = "KTB-008/1"


def check_gold(case):
    a, b = case["expected"]
    claim = "action" if a["value"] != b["value"] else "evidence" if a != b else "invariant"
    need(claim == case["kind"], "wrong contrast type")
    for w, expected in zip(case["worlds"], case["expected"], strict=True):
        symbolic = asdict(answer(History.parse(w["history"]), w["query"]))
        need(pack(symbolic) == pack(dict(expected, detail="")), "construction disagrees with reference")
    names = aliases(case["worlds"][0]["history"], "original")
    grades = grade(case, names, [pack(g) for g in case["expected"]])
    need(all(f["supported"] for f in grades), "strict judge rejected construction")


def plan(seed, revision):
    cases = generate(seed)
    for case in cases:
        check_gold(case)
    invocation = f"python -B -m ktb.necessity {{generate,evaluate,verify}} --seed {seed} --out DIR"
    return dict(protocol=PROTOCOL, seed=seed, revision=revision, invocation=invocation, cases=cases)


def grade(case, mapping, replies):
    scores = []
    for i, (world, reply) in enumerate(zip(case["worlds"], replies, strict=True)):
        original = dict(history=world["history"], queries=[world["query"]], truth=[case["expected"][i]])
        flags = side_score(original, 0, mapping, reply, "stop")
        scores.append(dict(flags, side=i))
    return scores


def trial(case, width, arm):
    mapping, path, messages, masked = prompts(case["worlds"], case["path"], width, arm)
    # Only the actual UTF-8 prompt text reaches this pure reader. Lock before grading.
    replies = [reader.read(m) for m in messages]
    locked = reader.read(masked)
    scores = dict(
        full=grade(case, mapping, replies),
        swap=grade(case, mapping, replies[::-1]),
        masked=grade(case, mapping, [locked, locked]),
    )
    full = [dict(message=m, reply=r) for m, r in zip(messages, replies, strict=True)]
    return dict(axis=case["axis"], kind=case["kind"], digest=case["digest"], arm=arm, width=width,
                path=path, full=full, masked=dict(message=masked, reply=locked), scores=scores)


def check_trial(row):
    scores, kind = row["scores"], row["kind"]
    for fact in scores["full"]:
        need(fact["valid"] and fact["typed"] and fact["supported"]
             and not fact["false_grants"] and not fact["ungrounded"], "unsupported full reply")
    for swap in scores["swap"]:
        need(swap["typed"] == (kind != "action"), "swap action")
        need(swap["supported"] == (kind == "invariant"), "swap proof")
    blind = scores["masked"]
    need(all(f["valid"] and not f["abstained"] for f in blind), "invalid or abstaining mutant")
    if kind == "action":
        need(sum(f["typed"] for f in blind) <= 1, "masked action ceiling")
    else:
        need(all(f["typed"] for f in blind), "masked action changed")
    if kind == "invariant":
        need(all(f["supported"] for f in blind), "invariant proof changed")
    else:
        need(sum(f["supported"] for f in blind) <= 1, "masked proof ceiling")


def counts(rows):
    result = dict(rendered_pairs=len(rows))
    for group in ("full", "masked", "swap"):
        flags = [f for row in rows for f in row["scores"][group]]
        result[group] = dict(
            sides=len(flags), invalid=sum(not f["valid"] for f in flags),
            reasons=dict(Counter(f["reason"] for f in flags)),
            **{name: sum(f[name] for f in flags)
               for name in ("typed", "supported", "false_grants", "ungrounded", "abstained")},
        )
    return result


def summarize(panel, rows):
    failures = []
    for row in rows:
        try:
            check_trial(row)
        except ValueError as exc:
            size = sum(len(side["message"].encode()) for side in row["full"])
            failures.append((size, row["digest"], row["width"], row["arm"], str(exc)))
    result = {k: v for k, v in panel.items() if k != "cases"}
    result.update(
        semantic_pairs=len(panel["cases"]), masked_calls=len(rows), full_calls=2 * len(rows),
        failed_pairs=len(failures), smallest_failure=min(failures, default=None), totals=counts(rows),
        families={axis: counts([r for r in rows if r["axis"] == axis]) for axis in AXES},
        representations={f"{width}/{arm}": counts([r for r in rows
                                                   if r["arm"] == arm and r["width"] == width])
                         for width, arm in product(WIDTHS, ARMS)},
    )
    return result


def markdown(summary):
    counts = summary["totals"]
    lines = [
        f"# {PROTOCOL} public seed {summary['seed']}", "",
        f"Revision `{summary['revision']['head']}`", "",
        f"{summary['semantic_pairs']} semantic pairs in six representations. "
        f"{summary['masked_calls']} scalar masks matched byte for byte. "
        "Each masked reply has two grades.", "",
        "Reading | Sides | Typed | Supported | False grants | Ungrounded | Invalid | Abstentions",
        "---|---:|---:|---:|---:|---:|---:|---:",
    ]
    for name in ("full", "masked", "swap"):
        lines.append(name + " | " + " | ".join(str(counts[name][k]) for k in (
            "sides", "typed", "supported", "false_grants", "ungrounded", "invalid", "abstained"
        )))
    lines.extend(["", f"Failed rendered pairs {summary['failed_pairs']}. "
                  f"Smallest failure {summary['smallest_failure'] or 'none'}.", ""])
    return "\n".join(lines).encode()


def blob(value):
    return (pack(value) + "\n").encode()


def receipt(files):
    return blob({name: sha256(data).hexdigest() for name, data in files.items()})


def artifacts(panel):
    rows = [trial(c, w, a) for c, w, a in product(panel["cases"], WIDTHS, ARMS)]
    summary = summarize(panel, rows)
    files = {
        "panel.json": blob(panel),
        "results.jsonl": b"".join(map(blob, rows)),
        "summary.json": blob(summary),
        "summary.md": markdown(summary),
    }
    files["complete.json"] = receipt(files)
    return files, summary


def inspect_results(actual, expected):
    if actual == expected:
        return
    rows, reference = actual.splitlines(), expected.splitlines()
    need(len(rows) == len(reference), "missing or duplicated rendering")
    for raw, target in zip(rows, reference, strict=True):
        if raw == target:
            continue
        row, expected_row = decode(raw), decode(target)
        need(len(row["full"]) == 2, "missing or duplicated side")
        inputs = [s["message"] for s in row["full"]]
        need(inputs[0] != inputs[1], "duplicated side")
        masked = project(inputs, expected_row["path"])
        need(masked == row["masked"]["message"] == expected_row["masked"]["message"],
             "masked reader boundary")
        for side, expected_side in zip(row["full"], expected_row["full"], strict=True):
            need(side["message"] == expected_side["message"], "full reader boundary")
            need(side["reply"] == expected_side["reply"], "reader action or citation")
        need(row["masked"]["reply"] == expected_row["masked"]["reply"], "masked reply")
        need(pack(row["scores"]) == pack(expected_row["scores"]), "score drift")
        raise ValueError("rendering metadata or serialization drift")
    raise ValueError("results serialization drift")


def execute(command, root, seed, revision):
    panel = plan(seed, revision)
    if command == "generate":
        root.mkdir(parents=True)
        (root / "panel.json").write_bytes(blob(panel))
        return panel
    raw = (root / "panel.json").read_bytes()
    need(decode(raw)["seed"] == seed, "seed mismatch")
    need(raw == blob(panel), "panel or revision drift")
    files, summary = artifacts(panel)
    if command == "evaluate":
        need({p.name for p in root.iterdir()} == {"panel.json"}, "expected only a fresh panel")
        for name, data in files.items():
            if name != "panel.json":
                with (root / name).open("xb") as stream:
                    stream.write(data)
    else:
        need(command == "verify", "unknown command")
        need({p.name for p in root.iterdir()} == set(files), "run inventory")
        inspect_results((root / "results.jsonl").read_bytes(), files["results.jsonl"])
        for name, data in files.items():
            need((root / name).read_bytes() == data, f"replay mismatch in {name}")
    need(not summary["failed_pairs"], f"smallest failure {summary['smallest_failure']}")
    return panel

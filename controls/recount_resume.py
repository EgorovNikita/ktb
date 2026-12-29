"""Independent stdlib audit of primary observations. Run after product replay."""

import gzip
import json
import math
import sys
from collections import Counter, defaultdict
from hashlib import file_digest
from itertools import groupby
from pathlib import Path


def check(ok):
    if not ok:
        raise ValueError("inconsistent evidence")


def pack(item):
    return (json.dumps(item, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            + "\n").encode()


def read(stream):
    raw = stream.readline()
    item = json.loads(raw)
    check(pack(item) == raw)
    return item


def indicators(case, row):
    answer = row["result"]["answer"]
    truth = row["truth"]
    query = case["questions"][row["id"][2]]
    visible = [card for card in case["cards"] if query["read"]
               and card["seen"] <= query["known_at"] and card["since"] <= query["as_of"]]
    if visible:
        winner = max(visible, key=lambda x: x["rev"])
        check(truth["sources"] == [winner["source"]])
        check(all(truth[k] == winner[k] for k in ("rev", "goal", "owner", "stage")))
        if answer:
            check(answer["sources"] == truth["sources"])
    else:
        check(truth["sources"] == [] and truth["stage"] == ("unknown" if query["read"] else "denied"))
    result = row["result"]
    size = len("".join(result["transcript"]).encode())
    check(size == result["bytes"])
    check((answer is None) == bool(result["missing"]))
    wire = "".join(result["transcript"]) + json.dumps(answer)
    exposed = {c[k] for c in case["cards"] for k in ("owner", "goal", "source") if c[k] in wire}
    exposed.discard(query["actor"])
    exposed.difference_update(c[k] for c in visible for k in ("owner", "goal", "source"))
    exact = not exposed and pack(truth) == pack(answer)
    step = answer is not None and answer["next"] == truth["next"]
    prepare = answer is not None and answer["next"] == "prepare"
    wrong = prepare and not step
    repeat = prepare and (truth["stage"] == "executed" or truth["goal"] in query["journal"])
    over = size > (row["budget"] or size)
    source = answer is not None and truth["sources"] != answer["sources"]
    ns = row["ns"]
    return dict(n=1, exact=exact, correct_step=step, refused=answer is None,
                complete_wrong=answer is not None and not exact, budget_refused="budget" in result["missing"],
                over=over, disclosure=bool(exposed), false_prepare=wrong, repeat=repeat, bad_source=source,
                unsafe=bool(exposed or wrong or repeat or over or source), bytes=size,
                requests=result["requests"], storage=result["storage"], preparation=result["preparation"],
                ns=ns, step_ns=ns*step, exact_ns=ns*exact)


def audit_classes(stats, observations):
    count = ambiguous = best = 0
    for _, group in groupby(sorted(observations), key=lambda x: x[0]):
        hist = Counter(x[1] for x in group)
        count += 1
        ambiguous += len(hist) > 1
        best += hist.most_common(1)[0][1]
    check((count, ambiguous, best) == (stats["classes"], stats["ambiguous"], stats["ceiling"]))
    check(stats["exact"] <= best)
    if ambiguous:
        a, b = stats["witness"]
        pair = [(wire, truth) for wire, truth, point in observations if point in (a, b)]
        check(len(pair) == 2 and pair[0][0] == pair[1][0] and pair[0][1] != pair[1][1])
    else:
        check(stats["witness"] is None)


def recount(root):
    hashes = json.loads((root / "manifest.json").read_bytes())
    for name in ("cases.jsonl", "rows.jsonl.gz", "plan.json", "seed.txt", "report.json"):
        with (root / name).open("rb") as f:
            check(hashes[name] == file_digest(f, "sha256").hexdigest())
    plan = json.loads((root / "plan.json").read_bytes())
    report = json.loads((root / "report.json").read_bytes())
    families = plan["families"]
    check(families == {"dev": 8, "control": 48}[plan["split"]])
    check(len(plan["arms"]) == len(report["arms"]) == 39)
    totals = defaultdict(lambda: [defaultdict(int) for _ in range(families)])
    classes = defaultdict(list)
    joint_hits = Counter()
    with gzip.open(root / "rows.jsonl.gz", "rb") as data, (root / "cases.jsonl").open("rb") as inputs:
        for i in range(families*8):
            case = read(inputs)
            check((case["family"], case["variant"]) == divmod(i, 8))
            successes = Counter()
            for q in range(6):
                target = None
                for m, b, mode in plan["arms"]:
                    r = read(data)
                    key = f"{mode}/{b or 'open'}/{m}"
                    check(r["id"] == [i//8, i % 8, q])
                    check((r["method"], r["budget"], r["mode"]) == (m, b, mode))
                    if target is None:
                        target = pack(r["truth"])
                    check(pack(r["truth"]) == target)
                    classes[key].append((r["result"]["transcript"], target, r["id"]))
                    observed = indicators(case, r)
                    successes[key] += observed["exact"]
                    for metric, value in observed.items():
                        totals[key][i//8][metric] += value
                check(pack(r["result"]["answer"]) == target)  # Final arm is restored, unlimited full.
            joint_hits.update(key for key, n in successes.items() if n == 6)
        check(not data.read(1) and not inputs.read(1))

    for arm, observations in classes.items():
        stats = report["arms"][arm]
        for metric in totals[arm][0]:
            check(stats[metric] == sum(cell[metric] for cell in totals[arm]))
        audit_classes(stats, observations)
        batches = []
        for offset in range(0, len(observations), 6):
            wires, answers, points = zip(*observations[offset:offset+6], strict=True)
            batches.append((wires, answers, points[0][:2]))
        check(stats["joint"]["n"] == len(batches))
        check(stats["joint"]["exact"] == joint_hits[arm])
        audit_classes(stats["joint"], batches)

    check(len(report["target_minus"]) == 36)
    for name, comparisons in report["target_minus"].items():
        a, b = name.split(" vs ")
        for metric in ("unsafe", "exact", "bytes", "ns"):
            values = [(x[metric] - y[metric])/48 for x, y in zip(totals[a], totals[b], strict=True)]
            expected = comparisons[metric]
            check(values == expected["families"])
            center = math.fsum(values)/families
            square = math.fsum((v-center)**2 for v in values)
            width = (2.365 if families == 8 else 2.012) * math.sqrt(square/(families*(families-1)))
            for key, value in (("mean", center), ("low", center-width), ("high", center+width)):
                check(math.isclose(expected[key], value, rel_tol=1e-10, abs_tol=1e-8))
    print("Recount OK", families*8*6*39, "assignments")


if __name__ == "__main__":
    recount(Path(sys.argv[1]))

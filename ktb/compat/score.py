"""Score observed vectors and derive finite ceilings from literal message classes."""

from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
from itertools import combinations

from .decision import prepare
from .design import ARMS, FAMILIES
from .oracle import reference
from .schema import line, require
from .wire import encode


def projected(history, arm):
    """Derive the intended reconstruction without the transmitted dictionary."""
    result = deepcopy(history)
    for row in result["facts"]:
        if row["kind"] == "revoke":
            if arm in ("final", "no_seen"):
                row["seen"] = 10
            if arm in ("final", "no_since"):
                row["since"] = 10
    return result


def _check_trial(case, trial, index, arm):
    require(set(trial) == {"index", "arm", "message", "restored", "answers", "packet_sha256"})
    require(type(trial["index"]) is int and trial["index"] == index and trial["arm"] == arm)
    frames = encode(case["history"], arm)
    require(line(trial["message"]) == line([part.decode() for part in frames]))
    restored = trial["restored"]
    require(line(restored) == line(projected(case["history"], arm)))
    for field in ("answers", "packet_sha256"):
        require(set(trial[field]) == set(FAMILIES))
    for family, probes in case["queries"].items():
        hashes, expected = [], []
        for query in probes:
            packet = prepare(restored, query)
            hashes.append(sha256(line(packet)).hexdigest())
            row = reference(restored, query)
            if row["status"] == "denied":
                require(line(packet) == line({"qid": query["qid"], "denied": True}))
            else:
                require(sorted(f["id"] for f in packet["support"]) == row["evidence"])
            expected.append(row)
        require(line(hashes) == line(trial["packet_sha256"][family]))
        require(line(expected) == line(trial["answers"][family]))
    return frames


def _targets(rows):
    return {
        "status": [r["status"] for r in rows],
        "support": [[r["evidence"], r["sources"]] for r in rows],
        "exact": rows,
    }


def _witness(cases, left, right, coord, message):
    """One raw scalar difference. The two complete messages are in trials.jsonl."""
    a, b = cases[left], cases[right]
    require(a["block"] == b["block"] and line(a["queries"]) == line(b["queries"]))
    changes = [
        [j, key, x[key], y[key]]
        for j, (x, y) in enumerate(zip(a["history"]["facts"], b["history"]["facts"], strict=True))
        for key in x if line(x[key]) != line(y[key])
    ]
    require(len(changes) == 1)
    return dict(cases=[left, right], coordinate=coord, change=changes[0],
                message_sha256=sha256(b"".join(message)).hexdigest())


def _cell(cases, label, rows):
    cohort, arm, family, target = label
    groups = defaultdict(list)
    correct = 0
    failed_blocks = set()
    for i, message, truth, observed in rows:
        groups[message].append((i, line(truth), truth))
        if line(truth) == line(observed):
            correct += 1
        else:
            failed_blocks.add(cases[i]["block"])
    best = bad = 0
    witness = None
    for message, members in groups.items():
        counts = Counter(y for _, y, _ in members)
        best += max(counts.values())
        if len(counts) == 1:
            continue
        bad += 1
        if witness is None:
            for (i, x, a), (j, y, b) in combinations(members, 2):
                distance = (cases[i]["variant"] ^ cases[j]["variant"]).bit_count()
                if x != y and distance == 1:
                    coord = None if target == "W" else next(
                        k for k in range(len(a)) if line(a[k]) != line(b[k])
                    )
                    witness = _witness(cases, i, j, coord, message)
                    break
    require(correct <= best and bool(bad) == (witness is not None))
    if arm == "full":
        require(correct == len(rows) == best)
    return dict(cohort=cohort, arm=arm, family=family, target=target, n=len(rows),
                classes=len(groups), ambiguous=bad, ceiling=best, correct=correct,
                blocks=len({cases[i]["block"] for i, *_ in rows}),
                blocks_with_error=len(failed_blocks), sufficient=not bad, witness=witness)


def summarize(cases, trials):
    """Reconstruct evidence from raw facts, independently of the read step."""
    cells = defaultdict(list)
    totals = defaultdict(Counter)
    stream = iter(trials)
    for index, case in enumerate(cases):
        cohort, history = case["cohort"], case["history"]
        truth = {f: [reference(history, q) for q in qs] for f, qs in case["queries"].items()}
        for arm in ARMS:
            trial = next(stream, None)
            require(type(trial) is dict)
            frames = _check_trial(case, trial, index, arm)
            cells[cohort, arm, "none", "W"].append((index, frames, history, trial["restored"]))
            for family, queries in case["queries"].items():
                expected, actual = truth[family], trial["answers"][family]
                questions = tuple(map(line, queries))
                condition = frames + questions
                a, b = _targets(expected), _targets(actual)
                count = totals[cohort, arm, family]
                count.update(histories=1, questions=len(queries), dictionary_bytes=len(frames[0]),
                             instruction_bytes=len(frames[1]), payload_bytes=len(frames[2]),
                             query_bytes=sum(map(len, questions)), reply_bytes=sum(len(line(r)) for r in actual))
                for target in a:
                    cells[cohort, arm, family, target].append((index, condition, a[target], b[target]))
                    count[target] += sum(line(x) == line(y) for x, y in zip(a[target], b[target], strict=True))
                from_history = {r["id"]: r for r in history["facts"]}
                for q, gold, read in zip(queries, expected, actual, strict=True):
                    denied = gold["status"] == "denied"
                    require(not denied or line(gold) == line(read))
                    early = any(from_history[key]["since"] > q["as_of"] or
                                from_history[key]["seen"] > q["known_at"] for key in read["evidence"])
                    require(arm != "full" or not early)
                    count["premature_citations"] += early
                    count["required_denials"] += denied
                    count["extra_denials"] += not denied and read["status"] == "denied"
    end = object()
    require(next(stream, end) is end)
    matrix = [_cell(cases, label, rows) for label, rows in cells.items()]
    counts = []
    for (cohort, arm, family), counter in totals.items():
        counter["input_bytes"] = sum(counter[k + "_bytes"] for k in ("dictionary", "instruction", "payload", "query"))
        counts.append(dict(cohort=cohort, arm=arm, family=family, **counter))
    return dict(format="compatibility-results/1", matrix=matrix, counts=counts)

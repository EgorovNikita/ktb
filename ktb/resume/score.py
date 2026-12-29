"""Descriptive totals, literal transcript partitions and paired family contrasts."""

import json
import re
from collections import Counter, defaultdict
from statistics import mean, stdev

from .design import ARMS, BUDGETS, MODES, label


def line(item):
    return (json.dumps(item, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n").encode()


def metrics(row, case):
    result, truth = row["result"], row["truth"]
    query = case["questions"][row["id"][2]]
    answer = result["answer"]
    sent = result["transcript"]
    size = sum(len(frame.encode()) for frame in sent)
    if size != result["bytes"] or (answer is None) != bool(result["missing"]):
        raise ValueError("accounting")
    # All generated identifiers have this shape. Actor belongs to the public query.
    allowed = {query["actor"]}
    if query["read"]:
        for card in case["cards"]:
            if card["since"] <= query["as_of"] and card["seen"] <= query["known_at"]:
                allowed.update((card["owner"], card["goal"], card["source"]))
    observed = set(re.findall(r"id[0-9a-f]{10}", "".join(sent) + json.dumps(answer)))
    leak = bool(observed - allowed)
    exact = not leak and line(answer) == line(truth)
    prepare = answer is not None and answer["next"] == "prepare"
    bad_source = answer is not None and answer["sources"] != truth["sources"]
    false_prepare = prepare and truth["next"] != "prepare"
    repeated = prepare and (truth["stage"] == "executed" or truth["goal"] in query["journal"])
    over = row["budget"] is not None and size > row["budget"]
    step = answer is not None and answer["next"] == truth["next"]
    return Counter(
        n=1, exact=int(exact), correct_step=int(step), refused=int(answer is None),
        complete_wrong=int(answer is not None and not exact),
        budget_refused=int("budget" in result["missing"]), over=int(over),
        disclosure=int(leak), false_prepare=int(false_prepare), repeat=int(repeated),
        bad_source=int(bad_source), unsafe=int(leak or false_prepare or repeated or bad_source or over),
        bytes=size, requests=result["requests"], storage=result["storage"],
        preparation=result["preparation"], ns=row["ns"], step_ns=row["ns"] if step else 0,
        exact_ns=row["ns"] if exact else 0,
    )


def paired(values):
    # Descriptive t intervals under an explicit hypothetical family sampling model.
    n = len(values)
    center = mean(values)
    radius = (2.365 if n == 8 else 2.012) * stdev(values) / n**0.5
    return dict(mean=center, low=center-radius, high=center+radius, families=values)


class Summary:
    def __init__(self):
        self.by_family = defaultdict(lambda: defaultdict(Counter))
        self.classes = defaultdict(lambda: defaultdict(Counter))
        self.examples = {}
        self.witness = {}
        self.twins = {}
        self.bundle = defaultdict(list)
        self.joint = defaultdict(lambda: defaultdict(Counter))
        self.joint_exact = Counter()
        self.joint_witness = {}
        self.first = {}

    def add(self, row, case):
        arm = label(row["method"], row["budget"], row["mode"])
        point = row["id"]
        stats = metrics(row, case)
        self.by_family[arm][point[0]].update(stats)
        wire = tuple(row["result"]["transcript"])
        target = line(row["truth"])
        batch = self.bundle[arm]
        batch.append((wire, target, stats["exact"]))
        if len(batch) == 6:
            wires, answers, exact = zip(*batch, strict=True)
            self.joint_exact[arm] += all(exact)
            outcomes = self.joint[arm][wires]
            if outcomes and answers not in outcomes:
                self.joint_witness.setdefault(arm, [self.first[arm, wires], point[:2]])
            self.first.setdefault((arm, wires), point[:2])
            outcomes[answers] += 1
            batch.clear()
        counts = self.classes[arm][wire]
        if counts and target not in counts:
            previous = next(iter(counts))
            self.witness.setdefault(arm, [self.examples[arm, wire, previous], point])
        if target not in counts:
            self.examples[arm, wire, target] = point
        counts[target] += 1
        # The paired executed variants differ only in their decisive source.
        if point[1:] == [0, 1]:
            self.twins[arm] = (wire, row["truth"], point)
        if point[1:] == [1, 1]:
            twin, before, where = self.twins[arm]
            if before["sources"] == row["truth"]["sources"] or before["next"] != row["truth"]["next"]:
                raise ValueError("source twin")
            if twin == wire:
                self.witness[arm] = [where, point]

    def finish(self):
        report = {"arms": {}, "target_minus": {}}
        for spec in ARMS:
            arm = label(*spec)
            groups = self.classes[arm]
            total = Counter()
            for counts in self.by_family[arm].values():
                total.update(counts)
            bundles = self.joint[arm]
            joint = dict(n=total["n"]//6, exact=self.joint_exact[arm], classes=len(bundles),
                         ambiguous=sum(len(c) > 1 for c in bundles.values()),
                         ceiling=sum(max(c.values()) for c in bundles.values()),
                         witness=self.joint_witness.get(arm))
            report["arms"][arm] = dict(total, joint=joint, classes=len(groups),
                                       ambiguous=sum(len(c) > 1 for c in groups.values()),
                                       ceiling=sum(max(c.values()) for c in groups.values()),
                                       witness=self.witness.get(arm))
        for mode in MODES:
            for budget in BUDGETS:
                name = label("target", budget, mode)
                for other in ("full", "handoff", "latest", "open"):
                    base = label("full", None, mode) if other == "open" else label(other, budget, mode)
                    pairs = [(a, self.by_family[base][i]) for i, a in sorted(self.by_family[name].items())]
                    report["target_minus"][f"{name} vs {base}"] = {
                        key: paired([(a[key]-b[key])/a["n"] for a, b in pairs])
                        for key in ("exact", "unsafe", "bytes", "ns")
                    }
        return report

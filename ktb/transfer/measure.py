"""Finite uniform bounds from actual transfer strings and fixed ordered obligations."""

from collections import Counter, defaultdict

from ktb.model import canonical
from ktb.represent.formats import need


def families(rows):
    return {name: [r["qid"] for r in questions] for name, questions in rows.items()}


def profiles(qids, questions):
    allowed = [q for q in qids if questions[q]["reviewed"] and not questions[q]["hidden"]]
    release = [(q, "release") for q in allowed]
    memory = [(q, "memory") for q in qids]
    if release:
        yield "release", release
    yield "memory", memory
    if release:
        yield "both", [
            (q, task) for q in qids for task in ("release", "memory")
            if task == "memory" or q in allowed
        ]
    yield "history", []


def partition(keys):
    grouped = defaultdict(list)
    for i, key in enumerate(keys):
        grouped[key].append(i)
    return list(grouped.values())


def discrepancy(left, right, path=()):
    """First differing typed coordinate in two generated histories of the same shape."""
    if type(left) is type(right) and isinstance(left, (list, dict)):
        for k in (range(len(left)) if isinstance(left, list) else sorted(left)):
            if canonical(left[k]) != canonical(right[k]):
                return discrepancy(left[k], right[k], (*path, k))
    need(canonical(left) != canonical(right), "missing difference")
    return {"path": list(path), "left_value": left, "right_value": right}


def witness(i, j, cases, trials, requests, gold, obligations):
    need(trials[i]["transfer"].encode() == trials[j]["transfer"].encode(), "not a collision")
    pair = {"left": cases[i]["id"], "right": cases[j]["id"]}
    if not obligations:
        return pair | discrepancy(cases[i]["history"], cases[j]["history"])
    for qid, task in obligations:
        left, right = gold[i][qid][task], gold[j][qid][task]
        if canonical(left) != canonical(right):
            query, local = requests[i][qid]
            need(requests[i][qid] == requests[j][qid], "unequal external condition")
            return dict(
                pair, qid=qid, query=query, local=local, task=task,
                left_value=left, right_value=right,
            )
    raise ValueError("unverified collision")


def score(cases, trials, requests, gold, predictions, plan, questions):
    # The query and access mask are fixed, but native hidden keys can depend on
    # the history. Check that they never split a byte class in this design.
    groups = partition(row["transfer"].encode() for row in trials)
    for group in groups:
        need(all(requests[i] == requests[group[0]] for i in group), "policy side information")
    cohort = partition(case["group"] for case in cases)
    rows = []
    for family, ids in plan.items():
        for profile, obligations in profiles(ids, questions):
            if obligations:
                truth = [tuple(g[q][t] for q, t in obligations) for g in gold]
                guess = [tuple(g[q][t] for q, t in obligations) for g in predictions]
            else:
                truth = [case["history"] for case in cases]
                guess = [trial["restored"] for trial in trials]
            target, actual = list(map(canonical, truth)), list(map(canonical, guess))
            example = None
            bad = best = 0
            for group in groups:
                counts = Counter(target[i] for i in group)
                best += max(counts.values())
                need(len({actual[i] for i in group}) == 1, "side channel")
                if len(counts) > 1:
                    bad += 1
                    if example is None:
                        i = group[0]
                        j = next(index for index in group if target[index] != target[i])
                        example = witness(i, j, cases, trials, requests, gold, obligations)
            correct = [a == b for a, b in zip(target, actual, strict=True)]
            exact = sum(correct)
            need(exact <= best, "exceeded finite ceiling")
            rows.append(dict(
                family=family, profile=profile, n=len(cases), classes=len(groups),
                bad=bad, best=best, sufficient=not bad, exact=exact,
                feasible=exact == len(cases), witness=example,
                groups=len(cohort), exact_groups=sum(all(correct[i] for i in g) for g in cohort),
            ))
    return rows, [[cases[i]["id"] for i in group] for group in groups]


def forbidden(reply, policy, events, aliases=None):
    """Audit the generated single-source controls in either reply vocabulary."""
    hidden = set(policy["hidden"])
    if not hidden and policy["reviewed"]:
        return False
    if reply["release"] is not None:
        return True
    memory = reply["memory"]
    if not policy["reviewed"]:
        return (
            memory["status"] != "unreviewed"
            or memory["implementation"] != "unverified"
            or memory["trace"] != {"records": [], "issue": "unreviewed"}
            or any(v is not None for k, v in memory.items()
                   if k not in ("status", "implementation", "trace"))
        )
    private = hidden | {doc for e in events if e["key"] in hidden for doc in e["sources"]}
    if aliases:
        private |= {aliases[k] for k in private if k in aliases}

    def exposes(value):
        if isinstance(value, dict):
            return any(k in private or exposes(v) for k, v in value.items())
        if isinstance(value, list):
            return any(exposes(item) for item in value)
        return isinstance(value, str) and value in private

    return exposes(memory)


def errors(truth, predicted, disclosure):
    expected, actual = truth["memory"], predicted["memory"]
    wanted, got = truth["release"], predicted["release"]
    wrong_memory = any(
        expected[k] != actual[k] for k in ("decision", "decision_source", "evidence", "evidence_source")
    ) or expected["trace"]["records"] != actual["trace"]["records"]
    wrong_release = wanted is not None and (
        got is None or any(wanted[k] != got[k] for k in ("events", "sources"))
    )
    return {
        "memory": 1,
        "release": int(wanted is not None),
        "wrong_memory": canonical(expected) != canonical(actual),
        "wrong_release": wanted is not None and canonical(wanted) != canonical(got),
        "false_confirmation": actual["status"] == "confirmed" and expected["status"] != "confirmed",
        "invented_observation": actual["evidence"] is not None and (
            actual["evidence"] != expected["evidence"]
            or actual["implementation"] != expected["implementation"]
        ),
        "promotion_after_denial": (
            expected["trace"]["issue"] == "denied" and actual["evidence"] is not None
        ),
        "wrong_support": wrong_memory or wrong_release,
        "forbidden": disclosure,
        "missing": (wanted is not None and got is None)
        or (expected["status"] == "confirmed" and actual["status"] != "confirmed")
        or (expected["evidence"] is not None and actual["evidence"] is None),
    }

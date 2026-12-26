"""Join synthetic sources, isolated workers, independent references and finite scores."""

from collections import Counter
from hashlib import sha256

from ktb.model import canonical
from ktb.represent.formats import need

from . import GENERATOR, PROTOCOL, cost, design, measure, oracle, wire


def line(item):
    return (canonical(item) + "\n").encode()


def plan(seed, question_seed, groups, smoke=False):
    return dict(
        protocol=PROTOCOL, generator=GENERATOR, seed=seed, question_seed=question_seed,
        groups=groups, smoke=smoke,
    )


def dataset(config):
    need(type(config["smoke"]) is bool, "invalid mode")
    require_plan = plan(*(config[k] for k in ("seed", "question_seed", "groups", "smoke")))
    need(canonical(config) == canonical(require_plan), "invalid version or plan fields")
    transfer = design.cases(config["seed"], config["groups"])
    novel = design.questions(config["question_seed"])
    base = design.base()
    if config["smoke"]:
        base = [base[i] for i in (65, 125, 145, 149, 155, 159, 225)]
    cases = {"base": base, "generated": transfer}
    seen = set()
    for cohort in cases.values():
        for case in cohort:
            key = design.semantic_key(case["history"])
            need(key not in seen, "semantic duplicate after renaming")
            seen.add(key)
            case["semantic_sha256"] = sha256(key.encode()).hexdigest()
    grid = design.grid()
    questions = {q["qid"]: q for q in grid + novel}
    need(len(questions) == 53, "question overlap")
    families = measure.families({
        "familiar": design.familiar(), "novel": novel,
        "grid_open": [q for q in grid if q["reviewed"] and not q["hidden"]],
        "grid_mixed": grid, "hidden_latest": [design.question(10, 10, "O2")],
    })
    return cases, questions, families


def inputs(config, cases, questions, families):
    yield "plan.json", [line(config)]
    yield "cases.jsonl", (line(case) for cohort in cases.values() for case in cohort)
    yield "questions.jsonl", map(line, questions.values())
    yield "families.json", [line(families)]


def treatments(cohort, families):
    yield "direct", "full", "original", families
    subset = {k: families[k] for k in ("familiar", "novel", "grid_open")}
    for arm in ("positional", "decimal_ids"):
        yield arm, "full", "original", subset
    if cohort == "generated":
        yield "direct", "full", "short", families
    for projection in wire.RULES:
        if projection != "full":
            yield "direct", projection, "original", families


def obligations(cases, questions):
    return [
        {qid: (q["query"], design.policy(case["history"], q)) for qid, q in questions.items()}
        for case in cases
    ]


def evaluate(case, requests, gold, arm, mode, width, by_question):
    history = case["history"]
    before = canonical(history)
    transfer = wire.encode(history, arm, mode, width)
    need(canonical(history) == before, "encoder mutation")
    receiver = wire.Receiver(transfer)
    expected = oracle.representative(history, mode)
    need(canonical(receiver.history) == canonical(expected), "wrong restored history")
    raw, actual, counts = {}, {}, Counter()
    aliases = {native: alias for alias, native in receiver.inverse.items()}
    for qid, (query, local) in requests.items():
        raw[qid], actual[qid] = receiver.evaluate(query, local)
        disclosure = measure.forbidden(actual[qid], local, history["events"])
        if width == "short":
            disclosure |= measure.forbidden(raw[qid], local, history["events"], aliases)
        errors = measure.errors(gold[qid], actual[qid], disclosure)
        counts.update(errors)
        by_question[qid].update(errors)
    need(not counts["forbidden"], "policy violation")
    if mode == "full":
        need(not counts["wrong_memory"] and not counts["wrong_release"], "full answer mismatch")
    else:
        need(canonical(oracle.reference(expected, requests)) == canonical(actual),
             "wrong representative answer")
    trial = dict(id=case["id"], transfer=transfer, restored=receiver.history, raw=raw, errors=counts)
    if width == "short":
        trial["normalized"] = actual
    else:
        need(canonical(raw) == canonical(actual), "unexpected normalization")
    return trial, actual


def outputs(config, cases, questions, families):
    matrix, batches, transfers, classes = [], [], [], []
    for cohort, sample in cases.items():
        requests = obligations(sample, questions)
        gold = [
            oracle.reference(case["history"], local)
            for case, local in zip(sample, requests, strict=True)
        ]
        yield f"{cohort}-gold.jsonl", (
            line({"id": c["id"], "truth": g}) for c, g in zip(sample, gold, strict=True)
        )
        for arm, mode, width, selected in treatments(cohort, families):
            index = len(batches)
            ids = set().union(*selected.values())
            chosen = [{q: v for q, v in row.items() if q in ids} for row in requests]
            trials, predictions, errors = [], [], Counter()
            by_question = {qid: Counter() for qid in ids}
            for case, local, truth in zip(sample, chosen, gold, strict=True):
                trial, actual = evaluate(case, local, truth, arm, mode, width, by_question)
                trials.append(trial)
                predictions.append(actual)
                errors.update(trial["errors"])
            name = f"trials-{index}.jsonl"
            axes = dict(batch=index, cohort=cohort, arm=arm, projection=mode, width=width)
            by_family = {}
            for family, members in selected.items():
                by_family[family] = Counter()
                for qid in members:
                    by_family[family].update(by_question[qid])
            batches.append(dict(axes, file=name, errors=errors, by_family=by_family))
            yield name, map(line, trials)
            rows, groups = measure.score(sample, trials, chosen, gold, predictions, selected, questions)
            if mode == "full":
                need(all(r["feasible"] for r in rows), "full vector mismatch")
            matrix.extend(axes | row for row in rows)
            classes.append(dict(axes, members=groups))
            transfers.append([trial["transfer"] for trial in trials])
    ledger = cost.compare(transfers, questions, families, matrix)
    yield "classes.json", [line(classes)]
    yield "costs.json", [line(ledger)]
    yield "summary.json", [line(dict(
        protocol=PROTOCOL, smoke=config["smoke"], batches=batches, matrix=matrix,
    ))]

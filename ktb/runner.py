"""Experiment coordinator. The key stays outside the transport and reader."""

import hashlib
import json
from copy import deepcopy
from pathlib import Path

from . import __version__, judge, plan
from .channels import CHANNELS
from .model import Answer, History, canonical
from .permutation import permute
from .reader import answer


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def snapshot():
    root = Path(__file__).parent
    files = sorted([*root.glob("*.py"), root / "suite.sha256"])
    return digest(canonical({f.name: digest(f.read_bytes()) for f in files}).encode())


def load_suite(root):
    manifest = Path(__file__).with_name("suite.sha256").read_text(encoding="ascii")
    if (
        digest(Path(__file__).with_name("suite.sha256").read_bytes())
        != "ebcb2268d491c92c3d96c3c22e221f2da4b7deb3cc5192cb22071148fdd94877"
    ):
        raise ValueError("unexpected acceptance manifest")
    pinned = {path: sha for sha, path in (line.split() for line in manifest.splitlines())}
    paths = {
        p.relative_to(root).as_posix()
        for part in ("inputs", "judge")
        for p in (root / part).glob("*.json")
    }
    if paths != pinned.keys():
        raise ValueError(f"suite file mismatch: {sorted(paths ^ pinned.keys())}")
    data, hashes = {}, {}
    for path in sorted(paths):
        blob = (root / path).read_bytes()
        hashes[path] = digest(blob)
        if hashes[path] != pinned[path]:
            raise ValueError(f"suite checksum mismatch: {path}")
        data[path] = json.loads(blob)
    return {
        Path(p).stem: (data[p], data[p.replace("inputs/", "judge/")])
        for p in sorted(paths)
        if p.startswith("inputs/")
    }, hashes


def ask(history, requests):
    replies = []
    for qid, query in requests:
        try:
            result = answer(history, deepcopy(query))
        except Exception as exc:  # noqa: BLE001 - isolate independent benchmark trials
            result = Answer("error", detail=f"{type(exc).__name__}: {exc}")
        replies.append((qid, result))
    return replies


def transmit(codec, data, requests, corrupt, inverse):
    packet, stage, decoded = b"", "encode", None
    try:
        packet = codec.encode(data)
        if corrupt:
            packet = packet[: len(packet) // 2]
        stage = "decode"
        decoded = codec.decode(packet)
        stage = "validation"
        history = History.parse(decoded)
        restored = deepcopy(decoded)
        replies = ask(history, requests)
        if inverse:
            stage = "identity"
            restored = inverse.apply(restored)
            replies = [(qid, inverse.translate(result)) for qid, result in replies]
        error = None
    except Exception as exc:  # noqa: BLE001 - isolate independent benchmark trials
        # Keep the rejected material for diagnostics, never score invalid rows as knowledge.
        message = f"{stage}: {type(exc).__name__}: {exc}"
        error = {"stage": stage, "message": message, "rejected": decoded}
        restored = {"documents": [], "events": []}
        replies = [(qid, Answer("error", detail=message)) for qid, _ in requests]
    info = {"bytes": len(packet), "sha256": digest(packet)}
    if inverse and inverse.additions:
        info["delivered_to_restored"] = deepcopy(inverse.additions)
    return restored, replies, info, error


def experiment(codec, suite, mode, seed):
    worlds = {}
    perm_seed = seed + (mode == "shuffle_next") if mode in ("shuffle", "shuffle_next") else None
    for world, (public, key) in suite.items():
        data = plan.damage(public, world, mode)
        inverse = None
        if perm_seed is not None:
            data, inverse = permute(data, f"{perm_seed}/{world}")
        if world == "w17" and mode == "changed_key":
            key = deepcopy(key)
            key[0]["expected"]["value"] = "control"
        requests = [(item["id"], item["query"]) for item in key]
        if world == "w17" and mode == "unsupported":
            requests = [
                (qid, dict(q, op="absent_operation") if qid == "A7" else q) for qid, q in requests
            ]
        restored, replies, info, error = transmit(
            codec, data, requests, world == "w17" and mode == "broken", inverse
        )
        if world == "w17":
            if mode == "missing":
                replies = replies[1:]
            elif mode == "duplicate":
                replies.append(replies[0])
            elif mode == "unexpected":
                replies.append(("unplanned", replies[0][1]))
        worlds[world] = judge.score_world(public, restored, key, replies, info, error)
        submitted = dict(requests)
        for row in worlds[world]["questions"]:
            if submitted[row["id"]] != row["query"]:
                row["submitted_query"] = submitted[row["id"]]
                if row["actual"]["status"] == "unsupported":
                    row["first_boundary"] = "operation"
            if mode == "changed_key" and world == "w17" and row["id"] == key[0]["id"]:
                row["original_expected"] = suite[world][1][0]["expected"]
                if not row["semantic"]:
                    row["first_boundary"] = "evaluation"
    run = judge.aggregate(worlds, plan.PAIRS)
    run["permutation_seed"] = perm_seed
    return run


def outputs(run):
    return {w: [(q["id"], q["actual"]) for q in v["questions"]] for w, v in run["worlds"].items()}


def checks(mode, run, clean):
    problems = []

    def require(condition, label):
        if not condition:
            problems.append(label)

    m = run["metrics"]
    axes = ("semantic", "texts", "links", "proof", "actions", "pairs", "coverage")
    require(tuple(m[k]["total"] for k in axes) == (40, 28, 28, 28, 4, 2, 40), "planned denominators")
    observed = tuple(m[k]["n"] for k in axes) + (
        m["false_close"],
        m["false_issue"],
        m["ungrounded_grants"],
    )
    require(observed == plan.EXPECT[mode], f"expected {plan.EXPECT[mode]}, got {observed}")
    worlds = run["worlds"]
    target = worlds["w17"]
    if mode in plan.LOSSES:
        require(run["semantic_losses"] == plan.LOSSES[mode], "affected questions")
    if mode in ("clean", "shuffle", "shuffle_next"):
        require(run["transfer_intact"], "loss on equivalent transfer")
    else:
        require(not run["transfer_intact"], "undetected fault")
    if mode in ("shuffle", "shuffle_next", "changed_key"):
        require(canonical(outputs(run)) == canonical(outputs(clean)), "reader changed")
        for w, record in worlds.items():
            same = record["packet"] == clean["worlds"][w]["packet"]
            require(same == (mode == "changed_key"), f"packet identity {w}")
    for w, record in worlds.items():
        require(
            record["unexpected"] == (["unplanned"] if w == "w17" and mode == "unexpected" else []),
            f"unexpected IDs {w}",
        )
        error = record["error"]
        if w == "w17" and mode in plan.FAULTS:
            stage = "decode" if mode == "broken" else "validation"
            require(
                error and error["stage"] == stage and plan.FAULTS[mode] in error["message"], "diagnostic"
            )
            require(all(q["actual"]["status"] == "error" for q in record["questions"]), "error rows")
            require(record["metrics"]["accuracy_valid"]["rate"] is None, "zero denominator")
        else:
            require(not error, f"unexpected transport failure {w}")
    if mode in ("missing", "duplicate", "unsupported"):
        wanted = {"missing": "missing", "duplicate": "error", "unsupported": "unsupported"}[mode]
        row = next(q for q in target["questions"] if not q["valid"])
        require(row["actual"]["status"] == wanted and bool(row["actual"]["detail"]), "failure class")
    if mode == "wrong_source":
        require(
            run["proof_losses"] == ["w17/A5"]
            and target["diff"]["extra_links"] == [("h3", "k5")]
            and target["diff"]["rebound"] == ["h3"],
            "rebound evidence",
        )
    paths = {
        "environment": "z1.qualifiers.environment",
        "registration": "u8.recorded",
        "permission": "r2.value",
        "wrong_source": "h3.sources",
    }
    if mode in paths:
        require(
            [d["path"] for w in worlds.values() for d in w["diff"]["event_changes"]] == [paths[mode]],
            "changed event fields",
        )
    if mode == "empty":
        require(
            all(
                not q["semantic"]
                for q in target["questions"]
                if q["expected"]["value"] not in (None, "check")
            ),
            "positive answer from empty history",
        )
    return problems


def verify(root, seed):
    suite, hashes = load_suite(root)
    report = {
        "core": __version__,
        "report_version": 1,
        "suite": "KTB-001",
        "seed": seed,
        "inputs": hashes,
        "snapshot": snapshot(),
        "channels": {},
        "failures": [],
    }
    for name, codec in CHANNELS.items():
        runs = report["channels"][name] = {}
        for mode in plan.EXPECT:
            try:
                run = runs[mode] = experiment(codec, suite, mode, seed)
                failures = checks(mode, run, runs["clean"])
                if mode == "shuffle":
                    repeat = experiment(codec, suite, mode, seed)
                    run["repeat_identical"] = canonical(run) == canonical(repeat)
                    if not run["repeat_identical"]:
                        failures.append("non-deterministic")
            except Exception as exc:  # noqa: BLE001 - isolate independent benchmark trials
                failures = [f"{type(exc).__name__}: {exc}"]
                run = runs.setdefault(mode, {})
            run["test"] = "FAIL" if failures else "PASS"
            run["failures"] = failures
            report["failures"].extend(f"{name}/{mode}: {f}" for f in failures)
    if len(CHANNELS) < 2:
        report["failures"].append("two transports required")
    report["status"] = "FAIL" if report["failures"] else "PASS"
    return report

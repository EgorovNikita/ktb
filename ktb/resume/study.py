"""Freeze before drawing a question seed. Run and verify in separate commands."""

import argparse
import gzip
import json
import re
import secrets
from hashlib import file_digest
from pathlib import Path
from time import perf_counter_ns

from .design import ARMS, SPLITS, cases
from .oracle import reference
from .score import Summary, line

FILES = ("plan.json", "seed.txt", "cases.jsonl", "rows.jsonl.gz", "report.json")


def checksum(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def manifest(out):
    return line({name: checksum(out / name) for name in FILES})


def plan(split):
    package = Path(__file__).resolve().parent
    repo = package.parents[1]
    code = [*package.glob("*.py"), repo / "controls/recount_resume.py", repo / "RESUME.md"]
    return dict(protocol="resume/1", split=split, families=SPLITS[split], variants=8,
                questions=6, arms=ARMS, primary=4096,
                order=["safety", "exact", "bytes", "step latency"],
                files={p.relative_to(repo).as_posix(): checksum(p) for p in code})


def freeze(out, split):
    record = line(plan(split))
    out.mkdir(parents=True)
    (out / "plan.json").write_bytes(record)


def check_plan(out):
    raw = (out / "plan.json").read_bytes()
    split = json.loads(raw)["split"]
    if line(plan(split)) != raw:
        raise ValueError("changed plan or code")
    return split


def seed_line(seed):
    if not re.fullmatch("[0-9a-f]{32}", seed):
        raise ValueError("expected 32 lowercase hex digits")
    return (seed + "\n").encode()


def replay(case):
    from .engine import trial

    for index, q in enumerate(case["questions"]):
        expected = reference(case["cards"], q)
        for method, budget, mode in ARMS:
            start = perf_counter_ns()
            result = trial(case["cards"], q, method, budget, mode)
            elapsed = perf_counter_ns() - start
            yield dict(id=[case["family"], case["variant"], index], method=method,
                       budget=budget, mode=mode, truth=expected, result=result, ns=elapsed)


def run(out, seed=None):
    split = check_plan(out)
    if {p.name for p in out.iterdir()} != {"plan.json"}:
        raise ValueError("use a fresh freeze")
    if seed is None:
        seed = secrets.token_hex(16)
    with (out / "seed.txt").open("xb") as f:
        f.write(seed_line(seed))
    summary = Summary()
    with (out / "cases.jsonl").open("xb") as inputs, gzip.open(out / "rows.jsonl.gz", "xb", 1) as rows:
        for case in cases(split, seed):
            inputs.write(line(case))
            for row in replay(case):
                rows.write(line(row))
                summary.add(row, case)
    (out / "report.json").write_bytes(line(summary.finish()))
    (out / "manifest.json").write_bytes(manifest(out))


def verify_row(raw, expected):
    timing = json.loads(raw)["ns"]
    if type(timing) is not int or timing < 0:
        raise ValueError("timing")
    expected["ns"] = timing
    if line(expected) != raw:
        raise ValueError(f"changed observation {expected['id']}")
    return expected


def verify(out):
    split = check_plan(out)
    if manifest(out) != (out / "manifest.json").read_bytes():
        raise ValueError("changed manifest")
    raw = (out / "seed.txt").read_bytes()
    seed = raw.decode().strip()
    if seed_line(seed) != raw:
        raise ValueError("seed")
    summary = Summary()
    with (out / "cases.jsonl").open("rb") as inputs, gzip.open(out / "rows.jsonl.gz", "rb") as rows:
        for case in cases(split, seed):
            if inputs.readline() != line(case):
                raise ValueError("changed case")
            for row in replay(case):
                summary.add(verify_row(rows.readline(), row), case)
        if rows.read(1) or inputs.read(1):
            raise ValueError("extra evidence")
    report = summary.finish()
    if line(report) != (out / "report.json").read_bytes():
        raise ValueError("changed report")
    for arm, totals in report["arms"].items():
        if totals["over"] or totals["exact"] > totals["ceiling"]:
            raise ValueError(f"budget or observation invariant {arm}")
        if "/open/" in arm and totals["exact"] != totals["n"]:
            raise ValueError("unbounded full differs from oracle")
        if arm.endswith("/target") and totals["unsafe"] + totals["complete_wrong"]:
            raise ValueError("unsafe or inaccurate target")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="command")
    for name in ("freeze", "run", "verify"):
        command = commands.add_parser(name)
        command.add_argument("out", type=Path)
        if name == "freeze":
            command.add_argument("--control", action="store_true")
        if name == "run":
            command.add_argument("--seed", help="reproduction only, lowercase 128-bit hex")
    args = parser.parse_args()
    if args.command == "freeze":
        freeze(args.out, "control" if args.control else "dev")
    elif args.command == "run":
        run(args.out, args.seed)
    else:
        verify(args.out)
    print(f"{args.command} OK")


if __name__ == "__main__":
    main()

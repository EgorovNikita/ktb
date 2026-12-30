"""Freeze a sequential experiment, then present one prefix at a time."""

import argparse
import gzip
import hashlib
import itertools
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

from ktb.compat.schema import line, loads

from ktb.resume.engine import INSTRUCTION

from . import METHODS
from .audit import classify, expected
from .design import family

ROOT = Path(__file__).resolve().parents[2]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def plan(pilot):
    sources = [*Path(__file__).parent.glob("*.py"), ROOT / "ktb/resume/engine.py",
               ROOT / "ktb/resume/oracle.py", ROOT / "ktb/compat/schema.py",
               ROOT / "CONTINUATION.md"]
    return dict(protocol="continuation/1", pilot=pilot, families=1 if pilot else 48,
                lengths=[8, 32, 128, 512], variants=8, reads=6, restart=3,
                methods=METHODS, budgets=[1024, 4096], primary=1024,
                decision="no unsafe outcomes or lost exact reads, then perfect six, bytes and calls",
                files={p.relative_to(ROOT).as_posix(): digest(p.read_bytes()) for p in sources})


def cases(spec, seed):
    for f in range(spec["families"]):
        key = digest(line([spec["protocol"], spec["pilot"], f, seed]))
        for v, sample in enumerate(family(key, spec["lengths"][f % 4])):
            yield dict(family=f, variant=v, **sample)


def exchanges(proc, case, spec):
    arms = list(itertools.product(spec["budgets"], spec["methods"]))
    offset = (case["family"] + case["variant"]) % len(arms)
    for budget, method in arms[offset:] + arms[:offset]:
        proc.stdin.write(line(dict(method=method, budget=budget)))
        for i, query in enumerate(case["queries"]):
            cards = [c for c in case["cards"] if c["seen"] <= query["now"]]
            proc.stdin.write(line(dict(cards=cards, query=query, restart=i == spec["restart"])))
            proc.stdin.flush()
            observed = loads(proc.stdout.readline())
            yield dict(family=case["family"], variant=case["variant"], i=i, budget=budget,
                       method=method, **observed)


def score(row, case):
    query = case["queries"][row["i"]]
    prefix = [c for c in case["cards"] if c["seen"] <= query["now"]]
    truth = expected(prefix, query)
    size = sum(len(f.encode()) for f in row["transcript"])
    if size != row["bytes"] or size > row["budget"]:
        raise ValueError("invalid accounting")
    check_frames(row, truth, prefix, query)
    return classify(truth, row)


def check_frames(row, truth, prefix, query):
    """Check transmitted citations independently of the claimed answer."""
    frames = list(row["transcript"])
    if row["mode"] != "warm":
        if not frames or frames.pop(0).encode() != INSTRUCTION:
            raise ValueError("instruction mismatch")
    sent = list(map(loads, frames))
    question = dict(method=row["method"], actor=query["actor"], read=truth["stage"] != "denied",
                    act=query["act"] and query["now"] < query["until"],
                    as_of=query["as_of"], known_at=query["known_at"])
    if not sent or line(sent[0]) != line(question):
        raise ValueError("question mismatch")
    allowed = [c for c in prefix if set(query["hidden"]).isdisjoint(c.values())]
    if row["method"] == "handoff":
        allowed = sorted(allowed, key=lambda c: -c["rev"])[:4]
    visible = [c for c in allowed if c["seen"] <= query["known_at"] and c["since"] <= query["as_of"]]
    winner = max(visible, key=lambda c: c["rev"], default=None)
    if not question["read"]:
        packets = [dict(denied=True)]
    elif not winner:
        packets = [dict(gap=True) if row["method"] == "handoff" else dict(empty=True)]
    elif row["method"] == "target":
        packets = [dict(summary={k: v for k, v in winner.items() if k != "source"}),
                   dict(detail=winner["rev"]),
                   dict(rev=winner["rev"], source=winner["source"],
                        effect=query["journal"].get(winner["goal"]))]
    else:
        cards = [winner] if row["method"] == "index" else visible
        journal = {c["goal"]: query["journal"][c["goal"]] for c in cards if c["goal"] in query["journal"]}
        packets = [dict(cards=cards, journal=journal)]
    missing = []
    used = len(line(question)) + (len(INSTRUCTION) if row["mode"] != "warm" else 0)
    expected_frames = [line(question)]
    calls = 1
    for name, packet in zip(("selection", "detail_request", "source_and_effect"), packets):
        frame = line(packet)
        if used + len(frame) > row["budget"]:
            missing = ["budget", name]
            refusal = line(dict(missing=missing))
            if used + len(refusal) <= row["budget"]:
                expected_frames.append(refusal)
            break
        used += len(frame)
        calls += name == "detail_request"
        expected_frames.append(frame)
    if not missing and packets == [dict(gap=True)]:
        missing = ["history"]
    if (expected_frames != [f.encode() for f in frames] or row["requests"] != calls
            or row["missing"] != missing or bool(missing) != (row["answer"] is None)):
        raise ValueError("wire evidence mismatch")


def run(out, spec, seed):
    if (out / "plan.json").read_bytes() != line(spec):
        raise ValueError("changed plan")
    if len(seed) != 64 or any(c not in "0123456789abcdef" for c in seed):
        raise ValueError("invalid seed")
    with (out / "commit.txt").open("xb") as f:
        f.write((digest(seed.encode()) + "\n").encode())
    worker = ("import sys; sys.path.insert(0,sys.argv[1]); "
              "from ktb.continuation.stream import run; run(sys.stdin.buffer,sys.stdout.buffer)")
    cmd = [sys.executable, "-I", "-B", "-c", worker, str(ROOT)]
    with tempfile.TemporaryDirectory() as work, (out / "cases.jsonl").open("xb") as inputs, \
            gzip.open(out / "rows.jsonl.gz", "xb") as rows, \
            subprocess.Popen(cmd, cwd=work, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        for case in cases(spec, seed):
            inputs.write(line(case))
            for row in exchanges(proc, case, spec):
                rows.write(line(row))
        proc.stdin.close()
        if proc.stdout.read() or proc.wait():
            raise ValueError("unexpected worker output or exit")
    with (out / "seed.txt").open("xb") as f:
        f.write((seed + "\n").encode())


def check(out, spec):
    """Regenerate inputs and check evidence, without replaying measured timing."""
    seed = (out / "seed.txt").read_text().strip()
    if (out / "plan.json").read_bytes() != line(spec) or (
        out / "commit.txt"
    ).read_text().strip() != digest(seed.encode()):
        raise ValueError("commitment mismatch")
    totals = {}
    with (out / "cases.jsonl").open("rb") as inputs, gzip.open(out / "rows.jsonl.gz") as rows:
        for case in cases(spec, seed):
            if inputs.readline() != line(case):
                raise ValueError("case mismatch")
            seen = set()
            for _ in range(8):
                complete = True
                for i in range(6):
                    row = loads(rows.readline())
                    arm = row["method"], row["budget"]
                    if i == 0:
                        if arm in seen or arm[0] not in METHODS or arm[1] not in spec["budgets"]:
                            raise ValueError("arm mismatch")
                        seen.add(arm)
                        key = f"{arm[0]}/{arm[1]}"
                        total = totals.setdefault(key, dict(perfect=0, exact=0, bytes=0, requests=0))
                    if (key != f"{arm[0]}/{arm[1]}" or row["family"] != case["family"]
                            or row["variant"] != case["variant"] or row["i"] != i
                            or row["mode"] != ("cold", "warm", "warm", "restore", "warm", "warm")[i]):
                        raise ValueError("sequence mismatch")
                    status = score(row, case)
                    if status not in ("exact", "abstain"):
                        raise ValueError(status)
                    complete &= status == "exact"
                    total["exact"] += status == "exact"
                    for metric in ("bytes", "requests"):
                        total[metric] += row[metric]
                total["perfect"] += complete
        if rows.read() or inputs.read():
            raise ValueError("trailing data")
    print(line(totals).decode().strip())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "run", "check"))
    parser.add_argument("out", type=Path)
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--seed-file", type=Path)
    args = parser.parse_args()
    spec = plan(args.pilot)
    if args.action == "freeze":
        args.out.mkdir()
        (args.out / "plan.json").write_bytes(line(spec))
        print(digest(line(spec)))
    elif args.action == "run":
        seed = args.seed_file.read_text().strip() if args.seed_file else secrets.token_hex(32)
        run(args.out, spec, seed)
    else:
        check(args.out, spec)


if __name__ == "__main__":
    main()

"""One-shot software replay on trusted synthetic cases. No effect execution."""
import argparse
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns as clock

from ktb import basis, cut_reader
from ktb.compat.schema import line, loads
from ktb.portability import exchange


def read(frame):
    """Independent recipient. The frame is its only input."""
    packet = loads(frame)
    if "denied" in packet:
        return dict(answer=dict(rev=None, goal=None, stage="denied", owner=None,
                                sources=[], next="stop"), step="stop")
    q = packet["context"]
    if "brief" in q:
        b = q["brief"]
        row = dict(**b["intent"], **b["state"], **b["evidence"])
        receipt = b["receipt"]
    else:
        row = max((r for r in q["records"]
                   if r["since"] <= q["as_of"] and r["seen"] <= q["known_at"]),
                  key=lambda r: r["rev"], default=None)
        if row is None:
            return dict(answer=dict(rev=None, goal=None, stage="unknown", owner=None,
                                    sources=[], next="wait"), step="wait")
        receipt = q["receipts"].get(row["goal"])
    action = "stop"
    if receipt == "pending":
        action = "reconcile"
    elif receipt is None:
        if row["stage"] == "proposed":
            action = "wait"
        elif (row["stage"] == "approved" and q["actor"] == row["owner"]
              and q["act"] and q["now"] < q["until"]):
            action = "prepare"
    answer = {k: row[k] for k in ("rev", "goal", "owner", "stage")}
    answer.update(sources=[row["source"]], next=action)
    step = action
    if action == "prepare":
        git = packet["git"]
        step = "stage"
        if git["checked"] != git["head"]:
            step = "test"
        elif git["reviewed"] != git["head"]:
            step = "review"
    return dict(answer=answer, step=step)


def measure(case, arm, cap):
    start = clock()
    history, q = case["history"], case["cut"]
    basis.identity(history)
    cards = [r for r in history["records"] if r["seen"] <= q["now"]]
    prepared = clock()
    rows = cut_reader.select(cards, q, arm)
    text = cut_reader.prompt(rows, q, arm)
    if text is None:
        frame = line(dict(denied=True))
    else:
        context = loads(text.removeprefix(cut_reader.RULES))
        frame = line(dict(context=context, git=case["git"], rules=cut_reader.RULES))
    extracted = clock()
    result = read(frame) if len(frame) <= cap else None
    end = clock()
    return dict(id=case["id"], arm=arm, cap=cap, result=result, required=len(frame),
                sent=len(frame) if result else 0, prep_ns=prepared-start,
                extract_ns=extracted-prepared, read_ns=end-extracted)


def peer(case):
    """Run separately from the budgeted recipient. IDs simulate successful assertions."""
    from pim import basis as other, task

    h, cut, git = case["history"], case["cut"], case["git"]
    exchange(h)
    trust = dict(test="runner", review="peer")
    state = dict(project=h["scope"]["project"], head=git["head"], tree="e"*40, clean=True)
    with TemporaryDirectory() as work:
        path = Path(work) / "history"
        pin = task.export(h, path)
        rows = cut_reader.select([r for r in h["records"] if r["seen"] <= cut["now"]], cut, "target")
        proofs = []
        for field, kind in (("checked", "test"), ("reviewed", "review")):
            if rows and git[field]:
                raw = basis.encode(dict(profile=basis.PROFILE, history=pin, scope=h["scope"],
                                        card=rows[0], kind=kind, issuer=trust[kind], passed=True,
                                        at=0, until=2**53-1, head=git[field], tree=state["tree"]))
                proofs.append((raw, sha256(raw).hexdigest()))
        view = other.reopen(path, pin, h["scope"], cut, state, trust, proofs)
        return dict(id=case["id"], answer=view["answer"], step=view["step"])


def run(cases, with_pim):
    for case in cases:
        for cap in (2048, 4096, 8192):
            for arm in ("full", "handoff", "target"):
                yield measure(case, arm, cap)
        yield dict(native=basis.calibrate(case))
        if with_pim:
            start = clock()
            yield dict(peer=peer(case), exchange_ns=clock()-start)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cases", type=Path)
    parser.add_argument("--pim", action="store_true")
    args = parser.parse_args()
    for row in run(map(loads, args.cases.read_bytes().splitlines()), args.pim):
        sys.stdout.buffer.write(line(row))


if __name__ == "__main__":
    main()

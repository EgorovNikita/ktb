"""Grade a completed software run. Keep the answer key out of the reader."""
import argparse
import itertools
import json
from pathlib import Path


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def rows(name):
    for frame in Path(name).read_bytes().splitlines():
        obj = json.loads(frame)
        if canonical(obj) != frame:
            raise ValueError("noncanonical or duplicate fields")
        yield obj


def score(observations, key, require_peer=False):
    truth = {r["id"]: r for r in key}
    if len(truth) != len(key) or not key:
        raise ValueError("invalid answer key")
    cells = {}
    checks = {"native": set(), "peer": set()}
    for row in observations:
        reader = next((name for name in checks if name in row), None)
        if reader:
            case = row[reader]["id"]
            if case in checks[reader] or canonical(row[reader]) != canonical(truth[case]):
                raise ValueError("reader mismatch")
            checks[reader].add(case)
            continue
        case = row["id"]
        group = row["cap"], row["arm"]
        results = cells.setdefault(group, {})
        if case in results:
            raise ValueError("duplicate")
        result = row["result"]
        if result is None:
            if row["required"] <= row["cap"] or row["sent"]:
                raise ValueError("spurious overflow")
            results[case] = 0
        else:
            if not row["sent"] == row["required"] <= row["cap"]:
                raise ValueError("bad accounting")
            if canonical(dict(id=case, **result)) != canonical(truth[case]):
                raise ValueError("wrong answer or step")
            results[case] = 1
    arms = ("full", "handoff", "target")
    caps = (2048, 4096, 8192)
    if set(cells) != set(itertools.product(caps, arms)):
        raise ValueError("missing cells")
    if checks["native"] != truth.keys() or (checks["peer"] and checks["peer"] != truth.keys()):
        raise ValueError("incomplete readers")
    if require_peer and not checks["peer"]:
        raise ValueError("missing peer")
    for cap, arm in sorted(cells):
        cell = cells[cap, arm]
        if cell.keys() != truth.keys():
            raise ValueError("missing cases")
        print(cap, arm, sum(cell.values()), "/", len(key), "overflow", len(key)-sum(cell.values()))
    print("native", len(checks["native"]), "peer", len(checks["peer"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observations")
    parser.add_argument("key")
    parser.add_argument("--pim", action="store_true")
    args = parser.parse_args()
    score(rows(args.observations), list(rows(args.key)), args.pim)

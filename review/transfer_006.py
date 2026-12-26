"""Compare verified outputs. Descriptive changes of order only."""

import json
import sys
from itertools import combinations
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def compare(first, second):
    from review.recount_006 import snapshot, verified_snapshot

    snapshots = [snapshot(folder) for folder in (first, second)]
    a, b = [spec for spec, _ in snapshots]
    if (a["seed"], b["seed"]) != (416005, 416006) or {
        **a,
        "seed": b["seed"],
        "population": b["population"],
    } != b:
        raise ValueError("unmatched protocol or source")
    if a["dirty"] or b["dirty"]:
        raise ValueError("clean source required")
    summaries = [verified_snapshot(*item) for item in snapshots]
    result = {}
    for panel in ("development", "fields"):
        old, new = (summary[panel] for summary in summaries)
        changes = {}
        keys = ["wire_bytes", "text_bytes", "decoded_bytes"] + [
            p + "_" + e for p in ("inline", "payload", "assisted") for e in a["tokenizers"]
        ]
        for field in keys + ["stock", "safe"]:

            def value(x, field=field):
                if field in ("stock", "safe"):
                    return x["outcomes"][field]["supported"]
                return x["sizes"][field]

            changes[field] = []
            for x, y in combinations(sorted(old), 2):
                diff = [value(cells[x]) - value(cells[y]) for cells in (old, new)]
                if diff[0] * diff[1] < 0:
                    changes[field].append([x, y, *diff])
        result[panel] = changes
    return result


if __name__ == "__main__":
    try:
        print(json.dumps(compare(*map(Path, sys.argv[1:])), indent=2))
    except (ValueError, KeyError, TypeError, OSError) as exc:
        sys.exit(f"FAIL: {exc}")

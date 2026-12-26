"""Compare verified outputs. Descriptive changes of order only."""

import json
import sys
from itertools import combinations
from pathlib import Path


def compare(first, second):
    plans = [json.loads((d / "plan.json").read_bytes()) for d in (first, second)]
    a, b = plans
    if (a["seed"], b["seed"]) != (416005, 416006) or {
        **a,
        "seed": b["seed"],
        "population": b["population"],
    } != b:
        raise ValueError("unmatched protocol or source")
    summaries = [json.loads((d / "summary.json").read_bytes())["panels"] for d in (first, second)]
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
    print(json.dumps(compare(*map(Path, sys.argv[1:])), indent=2))

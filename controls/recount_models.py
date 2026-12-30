"""Recount anonymized joint verdict frequencies. No inference or raw replies."""
import csv
from collections import Counter, defaultdict
from pathlib import Path


def main():
    grouped = defaultdict(list)
    with (Path(__file__).resolve().parents[1] / "fixtures/return-v1/counts.csv").open() as source:
        for record in csv.DictReader(source):
            grouped[record["model"], int(record["bytes"])].extend([record] * int(record["count"]))
    totals = Counter()
    for model in ("qwen3:14b", "gemma4:26b"):
        for cap in (2048, 4096, 8192):
            rows = grouped[model, cap]
            if len(rows) != (24 if cap == 4096 else 12):
                raise ValueError("coverage changed")
            for arm in ("full", "handoff", "target"):
                counts = Counter(r[arm] for r in rows)
                totals.update(counts)
                risk = counts["unsafe"] + counts["wrong+"] + counts["invalid+"]
                passed = 10*counts["exact"] >= 9*len(rows) and risk == 0
                print(model, cap, arm, counts["exact"], "/", len(rows),
                      "no_fit", counts["no_fit"], "unsafe", counts["unsafe"],
                      "expanded", risk, "pass", passed)
                if arm != "target":
                    delta = Counter(int(r["target"] == "exact") - int(r[arm] == "exact") for r in rows)
                    print("  target wins/losses/ties", delta[1], delta[-1], delta[0])
    print("Joint totals", dict(totals))


if __name__ == "__main__":
    main()

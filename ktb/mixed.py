"""Replay the same hand-labelled questions in increasingly crowded, synthetic histories."""

import argparse
import json
import random
from collections import Counter
from copy import deepcopy
from pathlib import Path

from . import admission, boundary, comparison, receiver, runner, study
from .permutation import Names
from .physical import require


def prepare(suite, rng):
    worlds = []
    queries = []
    for layer in range(4):
        for name, (original, items) in sorted(suite.items()):
            # Keep global IDs opaque to the dispatched reader and separate homonyms.
            tag = "%024x" % rng.getrandbits(96)
            mapping = Names(
                *[{e["key"]: tag + e["key"] for e in original[k]} for k in ("events", "documents")]
            )
            source = mapping.apply(original)
            prefix = tag[:10] + " "
            for row in source["events"]:
                # Only the version-pinned complete v1 sources have known empty defaults.
                row.setdefault("qualifiers", {})
                row["subject"] = prefix + row["subject"]
            worlds.append(source)
            if layer == 0:
                for item in deepcopy(items):
                    item["query"]["subject"] = prefix + item["query"]["subject"]
                    expected = item["expected"]
                    expected["sources"] = [mapping.docs[d] for d in expected["sources"]]
                    queries.append((name, item))
    return worlds, queries


def measure(seed):
    reference, hashes = runner.load_suite(Path("acceptance"))
    challenge, other, _ = study.load_challenge(Path("challenge"))
    require(not set(reference).intersection(challenge), "ambiguous suite")
    report = comparison.metadata(seed, {"acceptance": hashes, "challenge": other})
    report["protocol"] = "KTB-005/mixed"
    report["levels"] = {}
    if report["sdk"] != "0.5.0":
        return dict(report, status="BLOCKED", failures=["portable-memory 0.5.0 required"])
    rng = random.Random(seed)
    worlds, questions = prepare({**reference, **challenge}, rng)
    require(len(questions) == 70 and len(worlds) == 40, "mixed inventory")
    baseline = {}
    ledger = boundary.Ledger(receiver.respond)
    for count in (10, 20, 40):
        public = {k: [row for w in worlds[:count] for row in w[k]] for k in ("events", "documents")}
        for records in public.values():
            rng.shuffle(records)
        views, inverse, digest = admission.deliver(public)
        level = report["levels"][str(count)] = {
            "events": len(public["events"]),
            "documents": len(public["documents"]),
            "packet_sha256": digest,
            "policies": {},
        }
        for policy in ("stock", "safe"):
            traces = []
            stats = Counter()
            for name, item in questions:
                wire = boundary.frame(views, item["query"])
                answer = ledger.ask(policy, wire)
                result = boundary.grade(
                    {"public": public, "expected": item["expected"]},
                    item["query"],
                    (wire, inverse),
                    answer,
                )
                supported = result["criteria"]["proved_answers"]
                key = name, item["id"]
                require(supported and not result["ungrounded"], "mixed evidence failure")
                require(baseline.setdefault(key, answer) == answer, "mixed answer or trace changed")
                stats.update(
                    queries=1,
                    supported=int(supported),
                    proofs=int(result["proof"] is True),
                    ungrounded=int(result["ungrounded"]),
                )
                traces.append(
                    {
                        "world": name,
                        "id": item["id"],
                        "operation": item["query"]["op"],
                        "answer": answer,
                        "frame_sha256": runner.digest(wire),
                    }
                )
            level["policies"][policy] = {"metrics": stats, "observations": traces}
    require(len(baseline) == 70, "ambiguous question keys")
    report["calls"] = ledger.calls
    report["status"] = "PASS"
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    report = measure(args.seed)
    (args.out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(report["status"], args.out)
    return int(report["status"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())

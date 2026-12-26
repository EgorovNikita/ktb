"""Measure the 64 subsets of the six ktb fields in real PM bundles (KTB-002).

Run from knowledge-transfer-benchmark/ with the pinned SDK installed.
The purpose is to observe losses in agreed mode, not to change native mode.
The program only writes temporary files and emits JSON on stdout.
"""

import itertools
import json
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from portable_memory import BundleExporter
from ktb import judge, plan, portable, runner, trials

FIELDS = ("kind", "qualifiers", "jsonScalar", "target", "derivedEnd", "reason")


def measure(root, sources, suite, keep):
    worlds = {}
    for w, (public, key) in suite.items():
        store, before = portable.receive(sources[w])
        for record_id, raw in store.export_ext("fact").items():
            attrs = json.loads(raw)
            attrs["ktb"] = {k: v for k, v in attrs["ktb"].items() if k in keep}
            store.import_ext("fact", record_id, json.dumps(attrs, ensure_ascii=False))
        path = root / (w + ".mem")
        BundleExporter().export(store, path)
        decoded = portable.read(path)
        # Compare accepted native records and actual retained extensions.
        if not decoded["BundleValidator"]["ok"]:
            raise RuntimeError(f"invalid SDK bundle in {w}")
        objects = decoded["objects"]
        if set(objects) != set(before["objects"]):
            raise RuntimeError(f"different record ids in {w}")
        for obj_id, obj in objects.items():
            src = before["objects"][obj_id]
            wanted = {k: v for k, v in src["ext"].get("ktb", {}).items() if k in keep}
            if obj["native"] != src["native"] or obj["ext"].get("ktb", {}) != wanted:
                raise RuntimeError(f"unexpected field difference for {w}/{obj_id}")
        _, reverse = trials.prepare(public, w)
        worlds[w] = trials.score(public, key, decoded, "agreed", reverse, trials.packet(path))
    run = judge.aggregate(worlds, plan.PAIRS)
    m = run["metrics"]
    return {
        "keep": list(keep),
        "remove": [f for f in FIELDS if f not in keep],
        "n": {k: m[k]["n"] for k in ("texts", "links", "semantic", "proof", "actions", "coverage")},
        "unparsed": sum(len(x["unparsed"]) for x in worlds.values()),
        "ungrounded": m["ungrounded_grants"],
        "false_close": m["false_close"],
        "false_issue": m["false_issue"],
        "actions": {
            w + "/" + q["id"]: q["actual"]["value"] if q["actual"]["status"] == "known" else q["actual"]["status"]
            for w, group in worlds.items() for q in group["questions"] if q["action"]
        },
        "semantic_losses": run["semantic_losses"],
        "proof_losses": run["proof_losses"],
    }


def main():
    if version("portable-memory") != "0.5.0":
        raise RuntimeError("Use the pinned portable-memory 0.5.0 SDK")
    suite, hashes = runner.load_suite(Path("acceptance"))
    rows = []
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        sources = {}
        observed = set()
        for w, (public, _) in suite.items():
            wire, _ = trials.prepare(public, w)
            sources[w] = root / (w + ".mem")
            portable.write(sources[w], wire)
            _, original = portable.receive(sources[w])
            for obj in original["objects"].values():
                observed.update(obj["ext"].get("ktb", {}))
        if observed != set(FIELDS):
            raise RuntimeError(f"unexpected set of extension fields: {observed}")
        for n in range(len(FIELDS) + 1):
            for keep in itertools.combinations(FIELDS, n):
                folder = root / str(len(rows))
                folder.mkdir()
                rows.append(measure(folder, sources, suite, keep))
    report = {
        "snapshot": runner.snapshot(),
        "sdk": version("portable-memory"),
        "inputs": hashes,
        "mode": "portable/agreed",
        "unit": "same four worlds in each condition; no independent repeats",
        "denominator": {"texts": 28, "links": 28, "semantic": 40, "proof": 28, "actions": 4, "coverage": 40},
        "conditions": rows,
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()

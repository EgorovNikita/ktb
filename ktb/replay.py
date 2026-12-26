"""Targeted physical remeasurement and exact comparison of knowledge fields."""

import argparse
import json
import tempfile
from copy import deepcopy
from pathlib import Path

from . import criteria, physical, plan, runner, study
from .model import canonical
from .physical import require


def normalized(record):
    data = deepcopy(record)
    clocks = []

    def visit(node):
        if isinstance(node, list):
            for value in node:
                visit(value)
        if isinstance(node, dict):
            if "accepted_sha256" in node and "createdAt" in node and "files" in node:
                clocks.append([node.pop("createdAt"), node["files"]["manifest.json"].pop("sha256")])
            for value in node.values():
                visit(value)

    visit(data)
    return runner.digest(canonical(data).encode()), clocks


def repeat(report, base, new, pairs, out):
    require(
        report["status"] == "PASS" and report["snapshot"] == runner.snapshot(),
        "wrong revision or incomplete study",
    )
    from .comparison import metadata

    current = metadata(report["seed"], report["inputs"])
    for k in ("sdk", "adapter_sha256", "mapping_sha256", "python"):
        require(current[k] == report[k], f"environment drift: {k}")
    require(
        report["study_sha256"] == runner.digest(Path(__file__).with_name("STUDY.md").read_bytes()),
        "study contract drift",
    )
    selections = {criteria.S4, criteria.FIELDS}
    for group in report["analysis"].values():
        for axis in group.values():
            selections.update(tuple(k) for k in axis["minimal"])
    for rows in report["bool_by_role"].values():
        for axis in criteria.analyze({"selected": rows}).values():
            selections.update(tuple(k) for k in axis["minimal"])
    # Both false grants reproduced in one condition. Also repeat a loss of type.
    for field in ("qualifiers", "jsonScalar"):
        selections.add(tuple(k for k in criteria.FIELDS if k != field))
    checks = []

    def compare(name, original, repeat):
        a, b = normalized(original), normalized(repeat)
        checks.append({"name": name, "same": a[0] == b[0], "before": a, "after": b})

    for name, suite in (("acceptance", base), ("challenge", new)):
        with tempfile.TemporaryDirectory() as work:
            sources = {w: physical.source(Path(work), w, p) for w, (p, _) in suite.items()}
            for keep in sorted(selections):
                other = {}
                row = physical.condition(
                    suite, sources, keep, plan.PAIRS if name == "acceptance" else (), paired=other
                )
                repeat_role = dict(
                    criteria.annotate(other, plan.PAIRS if name == "acceptance" else ()), keep=keep
                )
                compare(
                    [name, "bool_by_role", keep],
                    study.lookup(report["bool_by_role"][name], keep),
                    repeat_role,
                )
                compare([name, keep], study.lookup(report["matrices"][name], keep), row)
    pair = next(p for p in pairs if p["id"] == "explicit_end")
    compare("explicit_end", report["explicit_end"], physical.explicit(new, pair, out / "examples"))
    return {
        "snapshot": runner.snapshot(),
        "status": "PASS" if all(c["same"] for c in checks) else "FAIL",
        "exclusions": [".mem manifest.createdAt", "derived manifest hash"],
        "checks": checks,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--repeat", type=Path)
    parser.add_argument("--suite", choices=["acceptance", "challenge"], default="challenge")
    parser.add_argument("--world")
    parser.add_argument("--question")
    parser.add_argument("--keep", nargs="*", choices=criteria.FIELDS, default=criteria.S4)
    args = parser.parse_args()
    base, hashes = runner.load_suite(Path("acceptance"))
    new, other, pairs = study.load_challenge(Path("challenge"))
    if not args.repeat and not (args.world and args.question):
        parser.error("specify --repeat or both --world and --question")
    args.out.mkdir(parents=True, exist_ok=False)
    if args.repeat:
        report = json.loads(args.repeat.read_bytes())
        require(report["inputs"] == hashes and report["challenge_inputs"] == other, "input drift")
        result = repeat(report, base, new, pairs, args.out)
    else:
        suite = new if args.suite == "challenge" else base
        public, key = suite[args.world]
        question = next(i for i in key if i["id"] == args.question)
        src = physical.source(args.out, args.world, public)
        data = physical.measure(src, public, [question], args.keep, args.out / "received.mem")
        result = {"snapshot": runner.snapshot(), "status": "PASS", "keep": args.keep, "record": data}
        print(canonical(data["questions"][0]))
    (args.out / "result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(result["status"])
    return int(result["status"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())

"""Run one predeclared public experiment or verify it against the same checkout."""

import argparse
import json
import platform
import subprocess
import zlib
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def plan(seed, out=None):
    from ktb import runner
    from review.fixtures import inventory

    from .formats import CODECS, LIMIT, need
    from .measure import ENCODINGS, PREFIX, sha

    need(Path.cwd().resolve() == ROOT, "run from the project root")
    libraries = {k: version(k) for k in ("msgpack", "portable-memory")}
    need(
        libraries == {"msgpack": "1.2.4", "portable-memory": "0.5.0"},
        "install pinned representation dependencies",
    )
    npm = json.loads((ROOT / "node_modules/js-tiktoken/package.json").read_bytes())
    need(npm["version"] == "1.0.21", "run npm ci")
    # Exclude only the newly created output directory from the source status.
    output = out.resolve() if out is not None else None
    status_args = ["status", "--porcelain", "--", "."]
    if output and output.is_relative_to(ROOT):
        status_args.append(":(exclude,literal)" + output.relative_to(ROOT).as_posix())
    scripts = {
        p.relative_to(ROOT).as_posix(): sha(p.read_bytes())
        for name in ("ktb", "review", "acceptance", "challenge")
        for p in (ROOT / name).rglob("*")
        if output not in p.parents
        and p.is_file()
        and p.suffix in (".py", ".cjs", ".json", ".sha256", ".md")
    }
    scripts["package-lock.json"] = sha((ROOT / "package-lock.json").read_bytes())
    return {
        "protocol": "KTB-006/1",
        "seed": seed,
        "mode": "public",
        "head": git("rev-parse", "HEAD"),
        "dirty": bool(git(*status_args)),
        "snapshot": runner.snapshot(),
        "scripts": scripts,
        "public_inputs": inventory(),
        "libraries": libraries,
        "node": subprocess.check_output(["node", "--version"], text=True).strip(),
        "python": platform.python_version(),
        "zlib": zlib.ZLIB_RUNTIME_VERSION,
        "tokenizers": dict.fromkeys(ENCODINGS, "js-tiktoken 1.0.21"),
        "prefix": PREFIX,
        "rendering": "UTF-8, padded standard Base64 for binary",
        "gzip": {"mtime": 0, "os": 3, "levels": [1, 6, 9]},
        "limit_bytes": LIMIT,
        "batching": "one packet per distinct history within each block",
        "reader_path": "symbolic after software decoding. Stock only on labelled, stock and safe elsewhere",
        "population": "pilot and crossed cells"
        if seed == 416005
        else "public transfer within known templates",
        "profiles": {
            k: {
                "legend": v.legend,
                "binary": v.binary,
                "lossy": v.lossy,
                "compression": int(k[-1]) if "gzip_" in k else None,
                "representation": "direct"
                if k.startswith("gzip_") or v.lossy
                else k.removesuffix("_gzip_6"),
            }
            for k, v in CODECS.items()
        },
    }


def run(out, seed):
    from .formats import need
    from .measure import aggregate, measures, tokenize
    from .report import dump, exports

    out.mkdir(parents=True, exist_ok=False)
    spec = plan(seed, out)
    (out / "plan.json").write_bytes(dump(spec))
    rows, strings = measures(ROOT, seed)
    tokenize(rows, strings)
    files = exports(spec, rows, aggregate(rows))
    need(plan(seed, out) == spec, "source changed during measurement")
    for name, data in files.items():
        if name != "plan.json":
            with (out / name).open("xb") as f:
                f.write(data)
    with (out / "complete.json").open("xb") as f:
        f.write(receipt(files))


def receipt(files):
    from .measure import sha
    from .report import dump

    return dump({name: sha(blob) for name, blob in files.items()})


def main(argv):
    parser = argparse.ArgumentParser(prog=f"python -m ktb {argv[0]}", description=__doc__)
    verify = argv[0] == "verify-representation"
    if not verify:
        parser.add_argument("--mode", choices=["public"], required=True)
        parser.add_argument("--seed", type=int, choices=[416005, 416006], required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv[1:])
    try:
        if verify:
            from review.recount_006 import verify as check

            check(args.out)
        else:
            run(args.out, args.seed)
    except (ValueError, TypeError, KeyError, ImportError, OSError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"FAIL: {exc}\n")
    print("PASS", args.out)
    return 0

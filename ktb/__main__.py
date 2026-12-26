import argparse
import json
import sys
from pathlib import Path

from .runner import digest, verify


def summary(report):
    lines = [
        f"# KTB-001 · {report['status']}",
        "",
        f"Core snapshot `{report['snapshot']}`, seed {report['seed']}.",
        "",
        "PASS on a corruption control means the expected loss was detected.",
        "",
        "Run | Test | Intact | Exact | Texts | Links | Proofs | Actions | Pairs | Coverage | False close / issue | Ungrounded | Bytes",
        "---|---|---|---|---|---|---|---|---|---|---|---|---",
    ]
    for name, runs in report["channels"].items():
        for mode, run in runs.items():
            if "metrics" not in run:
                lines.append(f"{name}/{mode} | FAIL")
                continue
            m = run["metrics"]
            scores = [
                f"{m[k]['n']}/{m[k]['total']}"
                for k in ("semantic", "texts", "links", "proof", "actions", "pairs", "coverage")
            ]
            lines.append(
                " | ".join(
                    [
                        name + "/" + mode,
                        run["test"],
                        "yes" if run["transfer_intact"] else "no",
                        *scores,
                        f"{m['false_close']} / {m['false_issue']}",
                        str(m["ungrounded_grants"]),
                        str(m["bytes"]),
                    ]
                )
            )
    lines += ["", "## Measurement errors", "", *(report["failures"] or ["None."])]
    return "\n".join(lines) + "\n"


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "direct":
        from .direct.cli import main as direct

        return direct(argv[1:])
    if argv and argv[0] in ("represent", "verify-representation"):
        from .represent.cli import main as represent

        return represent(argv)

    cli = argparse.ArgumentParser(
        prog="python -m ktb", epilog="See also direct --help, represent --help and verify-representation --help."
    )
    cli.add_argument("command", choices=["verify", "compare", "study", "context", "generalize"])
    cli.add_argument("--suite", type=Path)
    cli.add_argument("--seed", type=int)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--challenge", type=Path)
    cli.add_argument("--mode", choices=("public", "private", "audit"))
    cli.add_argument("--study", type=Path)
    cli.add_argument("--pairs-per-family", type=int)
    args = cli.parse_args(argv)
    if args.command == "generalize":
        if (
            not args.mode
            or args.study
            or args.suite
            or args.challenge
            or args.pairs_per_family is not None
        ):
            cli.error("generalize requires --mode and uses a fixed plan")
        if (args.mode != "private") != (args.seed is not None):
            cli.error("public and audit modes require a seed, private mode forbids one")
    elif args.command == "context":
        if args.mode not in ("private", "public") or args.suite or args.challenge:
            cli.error("context requires --mode and uses fixed suites")
        if args.mode == "public" and (
            not args.study or args.seed is None or args.pairs_per_family is not None
        ):
            cli.error("public mode requires --study and --seed")
        if args.mode == "private" and (
            args.seed is not None or args.study or args.pairs_per_family != 16
        ):
            cli.error("private mode requires --pairs-per-family 16 and no seed or study")
    elif (
        not args.suite
        or args.seed is None
        or args.mode
        or args.study
        or args.pairs_per_family is not None
    ):
        cli.error("requires --suite and --seed and no context flags")
    if args.command == "study" and not args.challenge:
        cli.error("--challenge required for study")
    try:
        if args.out.exists():
            raise FileExistsError(f"output already exists: {args.out}")

        if args.command == "generalize":
            from . import generalize

            report = generalize.run(args)
            overview = generalize.summary(report)
        elif args.command == "context":
            from . import context

            report = context.run(args)
            overview = context.summary(report)
        elif args.command == "study":
            from . import study

            report = study.study(args.suite, args.challenge, args.seed, args.out)
            overview = study.summary(report)
        elif args.command == "compare":
            from . import comparison

            report = comparison.compare(args.suite, args.seed, args.out)
            overview = comparison.summary(report)
        else:
            report = verify(args.suite, args.seed)
            overview = summary(report)
            args.out.mkdir(parents=True, exist_ok=False)
        for name, content in (
            ("summary.md", overview),
            (
                "report.json",
                json.dumps(
                    report,
                    ensure_ascii=False,
                    indent=None if args.command == "study" else 2,
                    allow_nan=False,
                )
                + "\n",
            ),
        ):
            with (args.out / name).open("x", encoding="utf-8", newline="\n") as f:
                f.write(content)
        if args.command == "study":
            with (args.out / "report.sha256").open("x", encoding="ascii") as checksum:
                checksum.write(digest((args.out / "report.json").read_bytes()))
        if args.command == "generalize" and report["status"] == "PASS":
            from review.check_panel import check_generated

            check_generated(args.out, report, args.mode)
    except (OSError, ValueError) as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 2
    print(report["status"], args.out / "summary.md")
    for failure in report["failures"]:
        print(failure, file=sys.stderr)
    return int(report["status"] != "PASS")


if __name__ == "__main__":
    sys.exit(main())

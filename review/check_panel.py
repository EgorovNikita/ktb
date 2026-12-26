"""Verify KTB-005/2. Arithmetic and provenance cannot attest process isolation."""

import argparse
import json
import math
import re
import sys
from hashlib import sha256
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(BASE))

from ktb import generalize, runner  # noqa: E402
from review import fixtures, recount_005  # noqa: E402
from review.panel_bounds import NOISE, check_series, count, cross_series, require  # noqa: E402

PLAN = "61c6253f7aa12e6c89d2578a3a14e81c233098c096f13bd9144880bbfcc3a39c"
CURRENT = "a05aebaa0c8192d0e85cc53dd3b5ff330648e3c9ee0c036a39a802dd2859abc9"
PREVIOUS = "a41c2302a982946c7a380b48a9d21f460afa3d7c4172ba43f36af38aacb4c58f"
SUITE = "ebcb2268d491c92c3d96c3c22e221f2da4b7deb3cc5192cb22071148fdd94877"
MAPPING = "b5b07a92cba6fc8abb4f661388a8029b07d36c0ce95e60b812fdd78fd9f16776"
ADAPTER = "c9313a99a89f016be0c777031d07e8a21748cc64acad51e6e195898b705eb598"
PRIVATE = "69d643985afebaac054fc4ed5b33083ae9affd6dcb39c369ee31ff75dd7df562"
PRIMARY = {"audit": "simulation", "public": "development", "private": "fresh"}
FIELDS = set(
    """core report_version snapshot python sdk adapter_sha256 mapping_sha256
failures mode status isolation attempts construction plan plan_sha256 elapsed_seconds
witnesses measurement calls""".split()
)


def strict(items):
    result = {}
    for k, v in items:
        require(k not in result, "duplicate key " + k)
        result[k] = v
    return result


def digest(b):
    return sha256(b).hexdigest()


def provenance(root, r, current):
    raw = (root / "plan.json").read_bytes()
    live = generalize.encode(generalize.freeze())
    require(digest(live) == CURRENT, "current components or plan drift")
    require(digest((BASE / "ktb/suite.sha256").read_bytes()) == SUITE, "suite drift")
    runner.load_suite(BASE / "acceptance")
    require(
        digest((BASE / "ktb/MAPPING.md").read_bytes()) == r["mapping_sha256"] == MAPPING, "mapping drift"
    )
    require(r["sdk"] == "0.5.0" and r["adapter_sha256"] == ADAPTER, "SDK or adapter drift")
    historical = digest(raw) == PLAN
    previous = digest(raw) == PREVIOUS
    require(not (current and (historical or previous)), "historical profile cannot qualify current run")
    require(
        (historical or previous or raw == live)
        and generalize.encode(r["plan"]) == raw
        and r["plan_sha256"] == digest(raw),
        "unrecognized plan",
    )
    components = r["plan"]["components"] | {"suite.sha256": SUITE}
    require(
        r["snapshot"]
        == digest(generalize.encode(components))
        == (
            fixtures.SNAPSHOT
            if historical
            else "77f619fea3b8fa79006e3c78713cd48042a76ccde100ce9b9047b43aa2e950c0"
            if previous
            else runner.snapshot()
        ),
        "snapshot mismatch",
    )
    require(
        r["core"] == ("0.5.1" if historical else "0.6.0" if previous else "0.7.0")
        and count(r["report_version"])
        and r["report_version"] == 6,
        "revision mismatch",
    )
    require(re.fullmatch(r"3\.\d+\.\d+", r["python"]), "Python version")
    require(
        digest((BASE / "controls/005/controls/queries.json").read_bytes())
        == r["plan"]["queries_sha256"],
        "query fixture drift",
    )
    return historical


def accounting(r, public):
    c = r["construction"]
    require(
        c.keys() == {"attempts", "cells", "accepted", "rejections"}
        and all(count(c[k]) for k in ("attempts", "cells", "accepted"))
        and c["cells"] == 64
        and c["accepted"] == 128
        and c["attempts"] <= 256,
        "construction",
    )
    rej = c["rejections"]
    require(
        rej.keys() <= {"duplicate history"}
        and all(count(n) and n for n in rej.values())
        and c["attempts"] == 128 + sum(rej.values()),
        "construction rejections",
    )
    w = r["witnesses"]
    names = r["plan"]["reserved"]
    require(
        w.keys() <= {m + "/" + s for m in names for s in ("action", "proof")}
        and all(count(n) and n for n in w.values()),
        "witness inventory",
    )
    for m in names:
        require(
            w.get(m + "/action", 0) + w.get(m + "/proof", 0) == (0 if public else 32), "witnesses " + m
        )


def markdown(mode, series, policies, data):
    lines = [
        f"# Generalization · {mode} · PASS",
        "Local seeded simulation only." if mode == "audit" else "",
        "",
        "Series | Policy | Exact | Supported | Both supported | Distinct inputs",
        "---|---|---|---|---|---",
    ]
    for s in series:
        for p in policies:
            v = data[s][p]["all"]
            lines.append(
                " | ".join(
                    [
                        s,
                        p,
                        str(v["exact"]) + "/" + str(v["queries"]),
                        str(v["supported"]) + "/" + str(v["queries"]),
                        str(v["supported_pairs"]) + "/" + str(v["pairs"]),
                        str(v["distinct_calls"]),
                    ]
                )
            )
    return "\n".join(lines) + "\n"


def check_generated(folder, report, mode):
    """Check writer output against the in-process result, without certifying an archive."""
    _validate(Path(folder), False, True, mode, generated=report)


def _validate(root, require_private, current, expected_mode, *, generated=None):
    blob = (root / "report.json").read_bytes()
    r = json.loads(blob, object_pairs_hook=strict)
    mode = r["mode"]
    require(mode in PRIMARY and (expected_mode is None or expected_mode == mode), "mode mismatch")
    public = mode == "public"
    private = mode == "private"
    require(not require_private or private, "fresh private mode required")
    require(
        r["status"] == "PASS" and count(r["attempts"]) and r["attempts"] == 1 and r["failures"] == [],
        "incomplete result",
    )
    require(
        r.keys()
        == FIELDS | (set() if private else {"seed"}) | ({"observations_sha256"} if public else set()),
        "report fields",
    )
    require(
        r["isolation"] == ("PASS" if private else "NOT_RUN") and (private or type(r["seed"]) is int),
        "isolation or seed",
    )
    t = r["elapsed_seconds"]
    require(type(t) in (float, int) and math.isfinite(t) and t >= 0, "duration")
    historical = provenance(root, r, current)
    accounting(r, public)
    primary = PRIMARY[mode]
    series = (["calibration", "unchanged"] if public else []) + [primary, "fields", *NOISE]
    data = r["measurement"]
    require(data.keys() == set(series), "series inventory")
    checked = sum(check_series(r["plan"], s, data[s], public) for s in series)
    cross_series(data, primary, r["calls"], r["plan"])
    files = {"plan.json", "report.json", "summary.md"} | ({"observations.json"} if public else set())
    require(
        {p.name for p in root.iterdir()} == files
        and all((root / p).is_file() and not (root / p).is_symlink() for p in files),
        "file inventory",
    )
    expected = markdown(mode, series, r["plan"]["policies"], data)
    view = (root / "summary.md").read_bytes().decode().replace("\r\n", "\n")
    if expected != view:
        i = next(
            (i for i, (a, b) in enumerate(zip(expected, view, strict=False)) if a != b),
            min(len(expected), len(view)),
        )
        raise ValueError(f"summary.md mismatch on line {1 + expected[:i].count(chr(10))}")
    if public:
        recount_005.audit(root, report=r)
    if generated is not None:
        require(generalize.encode(r) == generalize.encode(generated), "generated report drift")
    elif private:
        require(historical and digest(blob) == PRIVATE, "unrecognized private aggregate")
    if historical:
        # Only known archives can use the superseded source identity.
        pins = {v for k, v in fixtures.inventory().items() if k.endswith("/report.json")} | {PRIVATE}
        require(digest(blob) in pins, "unknown historical report")
    return {
        "status": "PASS",
        "mode": mode,
        "snapshot": r["snapshot"],
        "groups": checked,
        "verification": (
            "pinned archive"
            if historical
            else "public seed and fixed reader replay"
            if public
            else "aggregate bounds only"
        ),
        "report_sha256": digest(blob),
        "totals": {s: {p: g["all"] for p, g in data[s].items()} for s in series},
    }


def inspect(root, *, require_private=False, current=False, expected_mode=None):
    try:
        return _validate(Path(root), require_private, current, expected_mode)
    except (
        OSError,
        KeyError,
        AttributeError,
        IndexError,
        TypeError,
        OverflowError,
        RecursionError,
    ) as e:
        raise ValueError(f"invalid panel file or field: {e}") from e


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--require-private", action="store_true")
    parser.add_argument(
        "--current", action="store_true", help="Require the live core, excluding archived reports"
    )
    parser.add_argument("--mode", choices=PRIMARY)
    args = parser.parse_args()
    try:
        print(
            json.dumps(
                inspect(
                    args.folder,
                    require_private=args.require_private,
                    current=args.current,
                    expected_mode=args.mode,
                ),
                indent=2,
                sort_keys=True,
            )
        )
    except ValueError as exc:
        parser.exit(1, f"FAIL: {exc}\n")

"""Sensitivity checks on copies of actual packets. No changes to the pinned suite."""

import json
import shutil
import subprocess
import sys
import tempfile
from copy import deepcopy
from pathlib import Path

from . import judge, omp, runner
from .model import Answer, canonical
from .trials import ROUTES, packet


def isolated(path, route, expected):
    codec = "portable" if route == "portable" else "omp"
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        dest = root / "ktb"
        dest.mkdir()
        for module in ("__init__", "exchange", "model", codec):
            shutil.copyfile(Path(__file__).with_name(module + ".py"), dest / (module + ".py"))
        shutil.copytree(path, root / "packet")
        cmd = f"""import sys,json,pathlib
sys.path.insert(0,'.')
from ktb import {codec}
print(json.dumps({codec}.read(pathlib.Path('packet')),ensure_ascii=True,sort_keys=True))
"""
        process = subprocess.run(
            [sys.executable, "-I", "-B", "-c", cmd],
            cwd=root,
            capture_output=True,
            timeout=30,
            check=True,
        )
        actual = json.loads(process.stdout)
    return {
        "same": canonical(actual) == canonical(expected),
        "decoded_sha256": runner.digest(canonical(actual).encode()),
    }


def change_key(public, key, record):
    # Reuse the exact submissions, with no second call to either adapter or reader.
    changed = deepcopy(key)
    changed[0]["expected"]["value"] = "control"
    replies = [(r["id"], Answer(**r["actual"])) for r in record["questions"]]
    again = judge.score_world(
        public,
        record["restored"],
        changed,
        replies,
        record["packet"],
        unparsed=record.get("unparsed", {}),
    )
    diff = [
        a["id"]
        for a, b in zip(record["questions"], again["questions"], strict=True)
        if a["semantic"] != b["semantic"]
    ]
    return {
        "verdict_changes": diff,
        "answers_unchanged": all(
            a["actual"] == b["actual"]
            for a, b in zip(record["questions"], again["questions"], strict=True)
        ),
        "original": record["questions"][0],
        "modified": again["questions"][0],
    }


def validate_bytes(root):
    for line in (root / "CHECKSUMS").read_text(encoding="utf-8").splitlines():
        sha, path = line.split("  ", 1)
        if runner.digest((root / path).read_bytes()) != sha:
            raise ValueError(f"CHECKSUMS mismatch {path}")


def corrupt(folder, log, sdk):
    # Separate diagnostic from scored clean worlds, keep original bytes and ID.
    rows = {}
    for route in ("omp", "portable"):
        if log[route]["status"] != "PASS":
            continue
        src = folder / ROUTES[route]
        copy = folder / ("damaged." + route)
        shutil.copytree(src, copy)
        is_omp = route == "omp"
        rel = omp.STREAM if is_omp else "items/fact.jsonl"
        path = copy / rel
        blob = path.read_bytes()
        first = json.loads(blob.split(b"\n")[0])
        key = first["identifier" if is_omp else "id"]
        path.write_bytes(b"!" + blob[1:] if is_omp else blob[:1] + b" " + blob[1:])
        row = rows[route] = {"file": rel, "line": 1, "id": key, "packet": packet(copy)}
        try:
            if is_omp:
                omp.read(copy)
            else:
                validate_bytes(copy)
            row["local"] = "accepted"
        except ValueError as exc:
            row["local"] = str(exc)
        if not sdk:
            row["external"] = "BLOCKED"
        elif is_omp:
            from portable_memory.adapters.omp import OMPAdapter

            try:
                result = OMPAdapter.from_omp(copy, folder / "damaged.mem")
                row["external"] = {"accepted": True, "warnings": result.warnings}
            except ValueError as exc:
                row["external"] = {"accepted": False, "stage": "OMPAdapter.from_omp", "error": str(exc)}
        else:
            from portable_memory import BundleValidator

            result = BundleValidator().validate(copy)
            row["external"] = {
                "accepted": result.ok,
                "stage": "BundleValidator",
                "issues": result.issues,
            }
        row["local_stage"] = "OMP JSONL decode" if is_omp else "CHECKSUMS"
    return rows


def compare_bridge(log):
    # Compare effective origin as well as payload. A different manifest alone
    # does not mean the records acquired new identities.
    source, back = log["omp"], log["return"]

    def records(group):
        return {k: {"origin": group["manifest"]["origin"], **obj} for k, obj in group["objects"].items()}

    original = records(source)
    middle = log["bridge"]["intermediate"]["objects"]
    by_id = {m["native"]["sourceID"]: m for m in middle.values()}
    observations = {}
    for k, obj in original.items():
        ep = by_id.get(k, {})
        native = ep.get("native", {})
        kept = ep.get("ext", {}).get("omp", {})
        obs = observations[k] = {
            "episode": native.get("id"),
            "body_matches": obj["body"] == native.get("details"),
            "time_matches": obj.get("valid_from", obj["created_at"]) == native.get("eventTime"),
            "registration_matches": obj["created_at"] == native.get("ingestionTime"),
            "opaque_changes": list(
                judge.changes({field: v for field, v in obj.items() if field != "body"}, kept)
            ),
            "opaque_relations": [link["rel"] for link in kept.get("links", [])],
        }
        obs["ordinary_link_fields"] = sorted(
            set(native) & {"links", "episodeID", "target", "supersededBy", "evidenceEpisodeIDs"}
        )
    return {
        "intermediate": observations,
        "record_changes": list(judge.changes(original, records(back))),
        "manifest_changes": list(judge.changes(source["manifest"], back["manifest"])),
    }


def equivalence(run, clean):
    def normalized(r):
        return {
            w: {
                "diff": v["diff"],
                "questions": v["questions"],
                "error": v["error"],
                "restored": {
                    group: sorted(items, key=lambda row: row["key"])
                    for group, items in v["restored"].items()
                },
            }
            for w, v in r["worlds"].items()
        }

    return list(judge.changes(normalized(clean), normalized(run)))


MUTATIONS = {
    "wrong_source": {"path": "h3.sources", "before": ["n2"], "after": ["k5"]},
    "environment": {"path": "z1.qualifiers.environment", "before": "staging", "after": "production"},
}


def input_delta(original, damaged):
    changes = []
    for group in ("documents", "events"):
        changes.extend(
            judge.changes({e["key"]: e for e in original[group]}, {e["key"]: e for e in damaged[group]})
        )
    return changes


def field_value(data, path):
    key, *names = path.split(".")
    obj = next((e for e in data["events"] if e["key"] == key), {})
    for k in names:
        if not isinstance(obj, dict) or k not in obj:
            return {"present": False}
        obj = obj[k]
    return {"present": True, "value": obj}


def sensitivity(run, clean, control, submitted):
    a = clean["worlds"]["w17"]
    b = run["worlds"]["w17"]
    delta = input_delta(a["restored"], b["restored"])
    change = MUTATIONS[control]
    path = change["path"]
    before = field_value(a["restored"], path)
    after = field_value(b["restored"], path)
    if submitted != [change]:
        status = "INVALID_INPUT"
    elif delta == [change]:
        status = "OBSERVED"
    elif not before["present"] and not after["present"] and not delta:
        status = "ALREADY_ABSENT"
    else:
        status = "UNEXPLAINED"
    return {
        "field": path,
        "clean": before,
        "mutated": after,
        "observation": status,
        "first_boundary": (
            "mutation"
            if status == "OBSERVED"
            else "profile"
            if status == "ALREADY_ABSENT" and a["unparsed"]
            else "input"
            if status == "INVALID_INPUT"
            else "undetermined"
        ),
        "field_changes": delta,
        "changed_proofs": [
            y["id"]
            for x, y in zip(a["questions"], b["questions"], strict=True)
            if x["proof"] != y["proof"]
        ],
        "changed_actions": [
            y["id"]
            for x, y in zip(a["questions"], b["questions"], strict=True)
            if y["action"] and x["actual"] != y["actual"]
        ],
    }


def field_trace(record, trace, inverse, route, mode, submitted):
    """Join differences to real wire objects and verdicts without copying records into the codec."""
    rows = []
    ids = {v: k for k, v in inverse.events.items()}
    mutated = {d["path"] for d in submitted}
    for change in record["diff"]["event_changes"]:
        path = change["path"]
        event = path.partition(".")[0]
        wire = ids[event]
        if route == "portable":
            wire = "fact_" + wire
        obj = trace["objects"].get(wire)
        if path in mutated:
            boundary = "controlled input mutation"
        elif mode == "native" and obj:
            boundary = "profile projection"
        else:
            boundary = "undetermined"
        rows.append(
            {
                "path": path,
                "wire_id": wire,
                "first_boundary": boundary,
                "disk_file": "items/fact.jsonl" if route == "portable" else "memories.jsonl",
                "related_questions": [
                    q["id"]
                    for q in record["questions"]
                    if event in q["actual"]["events"]
                    or set(q["expected"]["sources"])
                    & set(
                        next(
                            (r["sources"] for r in record["restored"]["events"] if r["key"] == event), []
                        )
                    )
                ],
            }
        )
    return rows

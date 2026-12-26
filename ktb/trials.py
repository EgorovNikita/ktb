"""Coordinator only. IDs are mapped here, after the reader has responded."""

from dataclasses import asdict
from uuid import NAMESPACE_URL, uuid5

from . import judge, partial, receiver, runner
from .model import History, canonical, unique
from .permutation import Names, permute

MODES = ("native", "agreed")
ROUTES = {"omp": "direct.omp", "portable": "direct.mem", "return": "returned.omp"}


def prepare(data, world, shuffle=None):
    History.parse(data)
    inverse = None
    if shuffle is not None:
        data, inverse = permute(data, f"{shuffle}/{world}")

    def ids(group):
        return {
            k: str(uuid5(NAMESPACE_URL, canonical(["ktb", world, group, k])))
            for k in unique(data[group])
        }

    names = Names(ids("events"), ids("documents"))
    wire = names.apply(data)
    back = names.inverse()
    if inverse:
        for table, previous in ((back.docs, inverse.docs), (back.events, inverse.events)):
            for k, v in table.items():
                table[k] = previous[v]
    return wire, back


def packet(root):
    files = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            blob = path.read_bytes()
            files[path.relative_to(root).as_posix()] = {
                "bytes": len(blob),
                "sha256": runner.digest(blob),
            }
    if not files:
        raise ValueError(f"empty package {root.name}")
    return {"bytes": sum(v["bytes"] for v in files.values()), "files": files}


def observe(view, mode, requests, inverse):
    _, _, rejected = partial.partition(view["events"])
    History.parse({"events": [], "documents": view["documents"]})
    replies = [(qid, receiver.predict(view, query)) for qid, query in requests]
    restored = inverse.apply(view)
    return (
        restored,
        [(qid, inverse.translate(r)) for qid, r in replies],
        {inverse.events[k]: v for k, v in rejected.items()},
    )


def score(public, key, decoded, mode, inverse, info):
    requests = [(r["id"], r["query"]) for r in key]
    restored, replies, rejected = observe(decoded["views"][mode], mode, requests, inverse)
    result = judge.score_world(public, restored, key, replies, info, unparsed=rejected)
    result["restored"] = restored
    result["unparsed"] = rejected
    for q in result["questions"]:
        if q["actual"]["status"] == "unsupported":
            q["first_boundary"] = "profile.capability"
    if decoded.get("unresolved"):
        result["diff"]["unresolved"] = []
        for problem in decoded["unresolved"]:
            event = inverse.events[problem["event"]]
            affected = [
                q
                for q in result["questions"]
                if event in q["actual"]["events"] or not q["semantic"] or q["proof"] is False
            ]
            result["diff"]["unresolved"].append(
                {**problem, "event": event, "questions": [q["id"] for q in affected]}
            )
            for q in affected:
                q["first_boundary"] = "OMP link"

    return result


def make_packets(folder, wire, with_sdk, log):
    from . import omp

    packets = {}
    for route, path in ROUTES.items():
        dest = folder / path
        stage = "export"
        try:
            if route == "omp":
                omp.write(dest, wire)
                stage = "decode"
                decoded = omp.read(dest)
                if decoded["violations"]:
                    raise ValueError("invalid direct package")
            elif not with_sdk:
                log[route] = {
                    "status": "BLOCKED",
                    "stage": "dependency",
                    "reason": "portable-memory 0.5.0 required",
                }
                continue
            else:
                from . import portable

                if route == "portable":
                    portable.write(dest, wire)
                    stage = "validate/import"
                    decoded = portable.read(dest)
                else:
                    source = folder / ROUTES["omp"]
                    middle = folder / "converted.mem"
                    bridge = log["bridge"] = {}
                    stage = "OMPAdapter.from_omp / validate / to_omp"
                    portable.bridge(source, middle, dest, bridge)
                    bridge["packet"] = packet(middle)
                    stage = "return decode"
                    decoded = omp.read(dest)
                    if packet(source) != log["omp"]["packet"]:
                        raise ValueError("SDK modified source")
            info = packet(dest)
            log[route] = dict(
                status="PASS", packet=info, **{k: v for k, v in decoded.items() if k != "views"}
            )
            packets[route] = decoded
        except Exception as exc:  # noqa: BLE001 - separate failures by path
            log[route] = {"status": "FAIL", "stage": stage, "reason": f"{type(exc).__name__}: {exc}"}
    return packets


def probe(root, out):
    import json

    from .channels import CHANNELS

    public, key = [json.loads((root / d / "lumen.json").read_bytes()) for d in ("inputs", "judge")]
    wire, inverse = prepare(public, "lumen")
    log = {"inverse": asdict(inverse)}
    packets = make_packets(out, wire, True, log)
    scores = {}
    for name, codec in CHANNELS.items():
        restored, replies, info, error = runner.transmit(
            codec, public, [(i["id"], i["query"]) for i in key], False, None
        )
        scores[name] = judge.score_world(public, restored, key, replies, info, error)
    for route, decoded in packets.items():
        for mode in MODES:
            scores[f"{route}/{mode}"] = score(public, key, decoded, mode, inverse, log[route]["packet"])
    return {"trace": log, "scores": scores}

"""Physical .mem experiment and independent full-path controls."""

import json
import shutil
import tempfile
from copy import deepcopy
from pathlib import Path

from . import contrasts, criteria, judge, omp, receiver, runner, trials
from .channels import CHANNELS
from .model import canonical


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def source(root, world, public):
    from . import portable

    wire, inverse = trials.prepare(public, world)
    path = root / (world + ".mem")
    portable.write(path, wire)
    _, before = portable.receive(path)
    return path, inverse, before


def restrict(src, path, keep):
    from portable_memory import BundleExporter

    from . import portable

    original, inverse, before = src
    store, start = portable.receive(original)
    require(canonical(before) == canonical(start), "source changed between exports")
    expected = deepcopy(start["objects"])
    removed = {}
    for identifier, raw in store.export_ext("fact").items():
        ext = json.loads(raw)
        attrs = ext["ktb"]
        require(set(attrs) <= set(criteria.FIELDS), "unplanned extension")
        ext["ktb"] = {k: v for k, v in attrs.items() if k in keep}
        removed[identifier] = sorted(set(attrs) - set(keep))
        expected[identifier]["ext"] = ext
        store.import_ext("fact", identifier, canonical(ext))
    BundleExporter().export(store, path)
    decoded = portable.read(path)
    require(
        canonical(decoded["objects"]) == canonical(expected), "native field, identity or extension drift"
    )
    require(
        decoded["merged"] == 0
        and decoded["BundleValidator"]["ok"]
        and not decoded["BundleImporter"]["skipped_idempotent"]
        and not decoded["BundleImporter"]["skipped_tombstoned"],
        "unexpected SDK merge or rejection",
    )
    info = trials.packet(path)
    info.update(
        {
            "createdAt": json.loads((path / "manifest.json").read_bytes())["createdAt"],
            "accepted_sha256": runner.digest(canonical(decoded["objects"]).encode()),
            "validation": decoded["BundleValidator"],
            "import": decoded["BundleImporter"],
            "removed": removed,
            "exact_projection": True,
        }
    )
    return decoded, deepcopy(inverse), info


def measure(src, public, key, keep, dest=None, paired=None):
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "packet.mem"
        decoded, inv, info = restrict(src, path, keep)
        if paired is not None:
            frozen = json.dumps(decoded["objects"], ensure_ascii=False, allow_nan=False).encode()
            require(
                runner.digest(canonical(json.loads(frozen)).encode()) == info["accepted_sha256"],
                "accepted object drift",
            )
            stock = receiver.decode(json.loads(frozen), "stock")
            require(canonical(stock) == canonical(decoded["views"]["agreed"]), "stock decode drift")
            decoded["views"]["agreed"] = stock
            variant = receiver.decode(json.loads(frozen), "bool_by_role")
            record = trials.score(
                public,
                key,
                {"views": {"agreed": variant}},
                "agreed",
                deepcopy(inv),
                {
                    "bytes": info["bytes"],
                    "accepted_sha256": runner.digest(canonical(json.loads(frozen)).encode()),
                },
            )
            record.pop("restored")

            paired.update(record)
        result = trials.score(public, key, decoded, "agreed", inv, info)
        if dest:
            shutil.copytree(path, dest)
    require(not result["error"] and not result["unexpected"], "submission contract")
    require([q["id"] for q in result["questions"]] == [i["id"] for i in key], "incomplete question plan")
    for q in result["questions"]:
        require(
            q["actual"]["status"] not in ("missing", "error") and not q.get("rejected"),
            "invalid response",
        )
        if q["first_boundary"]:
            q["evaluation_boundary"] = q["first_boundary"]
            q["first_boundary"] = (
                "ktb extension filter" if any(info["removed"].values()) else q["first_boundary"]
            )
    return result


def condition(suite, sources, keep, pairs=(), out=None, paired=None):
    group = {}
    for w, (public, key) in suite.items():
        dest = None
        if out and w == "radio" and set(keep) == set(criteria.FIELDS) - {"qualifiers"}:
            dest = out / "radio-no-scope.mem"
        group[w] = measure(
            sources[w], public, key, keep, dest, paired.setdefault(w, {}) if paired is not None else None
        )
    run = criteria.annotate(group, pairs)
    run["measurement"] = "PASS"
    run["keep"] = keep
    run["removed"] = [k for k in criteria.FIELDS if k not in keep]
    for axis in ("texts", "links"):
        require(run["metrics"][axis]["rate"] == 1, f"{axis} changed")
    if set(keep) == set(criteria.FIELDS):
        require(run["transfer_intact"] and all(run["sufficient"].values()), "full agreement failed")
    return run


def explicit(suite, pair, out):
    public, key = suite[pair["world"]]
    item = next(q for q in key if q["id"] == pair["question"])
    results = {}
    for label, keep in (
        ("full", criteria.FIELDS),
        ("no_end", tuple(k for k in criteria.FIELDS if k != "derivedEnd")),
        ("S4", criteria.S4),
        ("S4+end", criteria.S4 + ("derivedEnd",)),
    ):
        objects = {}
        obs = results[label] = {"keep": keep}
        for side, data in contrasts.versions(public, pair).items():
            with tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                src = source(folder, pair["world"], data)
                path = folder / "packet.mem"
                decoded, inv, info = restrict(src, path, keep)
                objects[side] = decoded["objects"]
                question = {**item, "expected": pair["expected_" + side]}
                scored = trials.score(data, [question], decoded, "agreed", inv, info)
                obs[side] = {"packet": info, "result": scored["questions"][0]}
                if label in ("full", "S4"):
                    shutil.copytree(path, out / f"rental-{label}-{side}.mem")
        delta = obs["changes"] = list(judge.changes(objects["A"], objects["B"]))
        same = obs["identical"] = canonical(objects["A"]) == canonical(objects["B"])
        require(same == ("derivedEnd" not in keep), "explicit end collision invariant")
        if same:
            require(
                not (obs["A"]["result"]["semantic"] and obs["B"]["result"]["semantic"]),
                "no counterexample",
            )
            require(obs["A"]["result"]["actual"] == obs["B"]["result"]["actual"], "side channel")
        else:
            require(
                len(delta) == 1 and delta[0]["path"].endswith(".ext.ktb.derivedEnd"), "additional signal"
            )
            require(
                all(
                    obs[s]["result"]["semantic"] and not obs[s]["result"]["proof_error"]
                    for s in ("A", "B")
                ),
                "end recovery",
            )
    return results


def full_controls(suite, sdk, portable_full=None):
    names = [*CHANNELS, "omp"] + (["return"] if sdk else [])
    groups = {n: {} for n in names}
    traces = {}
    for world, (public, key) in suite.items():
        for name, codec in CHANNELS.items():
            groups[name][world] = contrasts.control(codec, public, key)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            direct, back = root / "direct.omp", root / "return.omp"
            wire, inverse = trials.prepare(public, world)
            omp.write(direct, wire)
            trace = traces[world] = {}
            for name, path in [("omp", direct), ("return", back)]:
                if name == "return":
                    if not sdk:
                        continue
                    from . import portable

                    portable.bridge(direct, root / "middle.mem", back, trace)
                    trace.pop("intermediate")
                decoded = omp.read(path)
                trace[name] = {
                    "violations": decoded["violations"],
                    "unresolved": decoded["unresolved"],
                    "strict_manifest": "FAIL" if decoded["violations"] else "PASS",
                }
                require(not decoded["unresolved"], "unresolved links in complete controls")
                require(name != "omp" or not decoded["violations"], "direct OMP manifest")
                groups[name][world] = trials.score(
                    public, key, decoded, "agreed", deepcopy(inverse), trials.packet(path)
                )
    results = {name: criteria.annotate(group) for name, group in groups.items()}
    if portable_full:
        results["portable"] = portable_full
    return {
        "traces": traces,
        "routes": {
            name: {
                "metrics": r["metrics"],
                "intact": r["transfer_intact"],
                "sufficient": r["sufficient"],
                "worlds": r["worlds"],
            }
            for name, r in results.items()
        },
        "blocked": [] if sdk else ["portable", "return"],
    }

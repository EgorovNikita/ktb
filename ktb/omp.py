"""OMP draft 0.6.1, minimal history subset. No Portable Memory dependency."""

import json
from hashlib import sha256
from uuid import NAMESPACE_URL, UUID, uuid5

from .exchange import STAMP, calendar, principal, views
from .model import canonical, unique

STREAM = "memories.jsonl"


def write(root, data):
    root.mkdir()
    rows = []
    docs, events = unique(data["documents"]), unique(data["events"])
    for key, doc in docs.items():
        rows.append(
            {"identifier": key, "body": doc["text"], "media_type": "text/plain", "created_at": STAMP}
        )
    for key, e in events.items():
        payload = {
            k: e[k] for k in ("kind", "subject", "attribute", "value", "reason", "qualifiers") if k in e
        }
        actor = principal(e["actor"])
        links = [{"rel": "supported_by", "type": "memory", "target": d} for d in e["sources"]]
        for field, rel in (("target", "ktb.checks"), ("replaces", "supersedes")):
            if field in e:
                links.append({"rel": rel, "type": "memory", "target": e[field]})
        for link in links:
            if link["target"] not in docs and link["target"] not in events:
                link["dangling"] = True
        obj = {
            "identifier": key,
            "media_type": "application/json",
            "links": links,
            "created_at": e["recorded"] + "T00:00:00Z",
            "valid_from": e["effective"] + "T00:00:00Z",
        }
        if actor:
            obj["provenance"] = [{"kind": actor, "id": e["actor"], "contribution": "authored"}]
        else:
            payload["actor"] = e["actor"]
        if "until" in e:
            obj["valid_until"] = e["until"] + "T00:00:00Z"
        rows.append(dict(obj, body=canonical(payload)))
    for row in rows:
        row["rev"] = sha256(canonical(row).encode()).hexdigest()
    blob = "".join(canonical(r) + "\n" for r in rows).encode()
    (root / STREAM).write_bytes(blob)
    store = uuid5(NAMESPACE_URL, "ktb/store/" + canonical(sorted(r["identifier"] for r in rows)))
    manifest = {
        "protocol_version": "0.6",
        "origin": f"store:{store}",
        "exported_at": STAMP,
        "intent": "copy",
        "profiles": ["minimal"],
        "selection": "history",
        "media_types": sorted({r["media_type"] for r in rows}),
        "files": [{"path": STREAM, "kind": "memories", "count": len(rows)}],
    }
    (root / "manifest.json").write_bytes(canonical(manifest).encode())


def check_uuid(key):
    if str(UUID(key)) != key:
        raise ValueError(f"noncanonical UUID {key}")


def read(root):
    manifest = json.loads((root / "manifest.json").read_bytes())
    if (
        manifest["protocol_version"] != "0.6"
        or not isinstance(manifest["origin"], str)
        or not manifest["origin"]
        or manifest["intent"] != "copy"
        or {"memories", "tombstones"} & manifest.keys()
    ):
        raise ValueError("invalid exchange manifest")
    calendar(manifest["exported_at"])
    faults = []
    if "files" in manifest:
        [entry] = manifest["files"]
        if entry["kind"] != "memories" or entry["path"] != STREAM:
            raise ValueError("record file mismatch")
        count = entry["count"]
    else:
        # Diagnostic salvage only. Preserve and expose the original manifest violation.
        if manifest.get("portablememory.memories") != STREAM:
            raise ValueError("missing files")
        faults.append("§4.1 files absent, read via portablememory.memories")
        count = sum(manifest["portablememory.counts"].values())
        sums = (root / "CHECKSUMS").read_bytes()
        if sha256(sums).hexdigest() != manifest[
            "portablememory.checksums_digest"
        ] or sums.decode().split() != [sha256((root / STREAM).read_bytes()).hexdigest(), STREAM]:
            raise ValueError("bad SDK checksums")
    if sorted(p.name for p in root.glob("*.jsonl")) != [STREAM]:
        raise ValueError("undeclared stream")
    out = views()
    objects = {}
    unresolved = []
    with (root / STREAM).open(encoding="utf-8") as stream:
        for i, line in enumerate(stream, 1):
            try:
                obj = json.loads(line)
            except ValueError as exc:
                raise ValueError(f"{STREAM} line {i}: {exc}") from exc
            key = obj["identifier"]
            check_uuid(key)
            if (
                key in objects
                or not isinstance(obj["rev"], str)
                or not obj["rev"].strip()
                or not isinstance(obj["body"], str)
            ):
                raise ValueError(f"invalid object or ambiguous revision/origin for {key}")
            objects[key] = obj
    for key, obj in objects.items():
        origin = obj.get("origin", manifest["origin"])
        if not isinstance(origin, str) or not origin:
            raise ValueError(f"{key}: invalid object origin")
        for rel in ("supersedes", "ktb.checks"):
            if sum(link.get("rel") == rel for link in obj.get("links", [])) > 1:
                raise ValueError(f"{key}: ambiguous {rel}")
        recorded = calendar(obj["created_at"])
        if obj["media_type"] == "text/plain":
            for collection in out.values():
                collection["documents"].append({"key": key, "text": obj["body"]})
            continue
        if obj["media_type"] != "application/json":
            raise ValueError(f"unsupported media type {key}")
        event = {"key": key, "recorded": recorded, "sources": []}
        for field, wire in (("effective", "valid_from"), ("until", "valid_until")):
            if wire in obj:
                event[field] = calendar(obj[wire])
        for author in obj.get("provenance", []):
            if author.get("contribution") == "authored":
                event["actor"] = author["id"]
        agreed = {}
        for link in obj.get("links", []):
            problem = link_error(obj, link, objects, manifest["origin"])
            if problem:
                unresolved.append({"event": key, "link": link, "reason": problem})
                event.setdefault("link_errors", []).append(
                    f"{link.get('rel')}: {problem} ({link.get('target')})"
                )
                continue
            target = link["target"]
            if link["rel"] == "supported_by":
                event["sources"].append(target)
            elif link["rel"] == "supersedes" and target != key:
                event["replaces"] = target
            elif link["rel"] == "ktb.checks":
                agreed["target"] = target
        out["native"]["events"].append(event)
        payload = json.loads(obj["body"])
        if (
            payload.keys() - {"kind", "subject", "attribute", "value", "reason", "qualifiers", "actor"}
            or payload.keys() & event.keys()
        ):
            raise ValueError(f"unexpected body fields {key}")
        out["agreed"]["events"].append({**event, **payload, **agreed})
    if (
        type(count) is not int
        or count != len(objects)
        or sorted({r["media_type"] for r in objects.values()}) != sorted(manifest["media_types"])
    ):
        raise ValueError("manifest count/media mismatch")
    return {
        "views": out,
        "objects": objects,
        "manifest": manifest,
        "violations": faults,
        "unresolved": unresolved,
    }


def link_error(obj, link, objects, default):
    origin = obj.get("origin", default)
    if link.get("type", "memory") != "memory" or link.get("origin", origin) != origin:
        raise ValueError(f"{obj['identifier']}: nonlocal link outside profile")
    if link.get("dangling", False) is not False:
        return "dangling or invalid dangling flag"
    target = link.get("target")
    if not isinstance(target, str) or target not in objects:
        return "unresolved target"
    dest = objects[target]
    if dest.get("origin", default) != link.get("origin", origin):
        return "target origin mismatch"
    if "rev" in link and link["rev"] != dest["rev"]:
        return "pinned revision unavailable"
    if link.get("rel") not in {"supported_by", "ktb.checks", "supersedes"}:
        raise ValueError(f"{obj['identifier']}: unsupported relation")
    if target == obj["identifier"]:
        raise ValueError(f"{target}: self revision outside profile")
    expected = "text/plain" if link["rel"] == "supported_by" else "application/json"
    if dest["media_type"] != expected:
        return "wrong target type"
    return None

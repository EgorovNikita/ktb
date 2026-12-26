"""Pinned optional SDK. Only accepted store records feed the reader."""

import json
from dataclasses import asdict

import portable_memory as pm
from portable_memory.adapters.omp import OMPAdapter

from .exchange import calendar, instant, principal, views
from .model import canonical, unique


class Store(pm.InMemoryStore):
    def __init__(self):
        super().__init__("ktb/0.2")
        self.facts = {}

    def export_facts(self):
        return list(self.facts.values())

    def import_fact(self, f):
        self.facts[f.id] = f


def write(root, data):
    store = Store()
    for key, doc in unique(data["documents"]).items():
        episode = pm.PortableEpisode(
            id="ep_" + key,
            event_time=instant(),
            mention_time=instant(),
            ingestion_time=instant(),
            source_type="note",
            actors=[],
            summary="Source document",
            details=doc["text"],
            sensitivity="low",
            metadata={},
            categories=[],
            importance=0.5,
            confidence=1.0,
            lifecycle_state="HOT",
            extraction_state="done",
            access_count=0,
            pinned=False,
            vault_refs=[],
        )
        store.import_episode(episode, None)
    events = unique(data["events"])
    successors = {}
    for e in events.values():
        if "replaces" in e:
            if e["replaces"] not in events or e["replaces"] in successors:
                raise ValueError("profile needs a single successor and present predecessor")
            successors[e["replaces"]] = e
    for key, e in events.items():
        [source] = e["sources"]
        extra = {k: e[k] for k in ("kind", "qualifiers", "reason") if k in e}
        if "target" in e:
            extra["target"] = "fact_" + e["target"]
        value = e["value"]
        if type(value) is not str:
            extra["jsonScalar"] = True
            value = canonical(value)
        successor = successors.get(key)
        end = e.get("until")
        if successor and not end:
            end = successor["effective"]
            extra["derivedEnd"] = True
        kind = principal(e["actor"])
        if not kind:
            extra["actor"] = e["actor"]
        fact = pm.PortableFact(
            id="fact_" + key,
            episode_id="ep_" + source,
            subject=e["subject"],
            predicate=e["attribute"],
            obj=value,
            text=f"{e['subject']} {e['attribute']} {value}",
            t_valid_from=instant(e["effective"]),
            t_valid_to=instant(end) if end else None,
            created_at=instant(e["recorded"]),
            confidence=1.0,
            importance=0.5,
            superseded_by="fact_" + successor["key"] if successor else None,
            asserted_by=("user" if kind == "human" else kind) + ":" + e["actor"] if kind else None,
            claim_class="observed" if e["kind"] == "check" else "asserted",
        )
        store.import_fact(fact)
        store.import_ext("fact", fact.id, canonical({"ktb": extra}))
    pm.BundleExporter().export(store, root)


def identifier(value, prefix):
    if not value.startswith(prefix):
        raise ValueError(f"unexpected ID {value}")
    return value[len(prefix) :]


def receive(root):
    validation = pm.BundleValidator().validate(root)
    if not validation.ok:
        raise ValueError(f"BundleValidator: {validation.issues}")
    if validation.manifest.format != "1.2.0":
        raise ValueError(f"unexpected format {validation.manifest.format}")
    store = Store()
    report = pm.BundleImporter().import_bundle(store, root, reembed=False)
    objects = {}
    for group, records in (("episode", store.episodes), ("fact", store.facts)):
        extras = store.export_ext(group)
        for key, row in records.items():
            objects[key] = {
                "native": json.loads(pm.to_line(row)),
                "ext": json.loads(extras.get(key, "{}")),
            }
    meta = {
        "BundleValidator": {
            "ok": validation.ok,
            "issues": validation.issues,
            "format": validation.manifest.format,
            "counts": validation.manifest.counts,
        },
        "BundleImporter": asdict(report),
        "stored": {"episode": len(store.episodes), "fact": len(store.facts)},
        "merged": sum(report.applied.values()) - len(objects),
        "objects": objects,
    }
    return store, meta


def read(root):
    store, meta = receive(root)
    out = views()
    predecessors = {f.superseded_by: f.id for f in store.facts.values() if f.superseded_by}
    for episode in store.episodes.values():
        for collection in out.values():
            collection["documents"].append(
                {"key": identifier(episode.id, "ep_"), "text": episode.details}
            )
    for f in store.facts.values():
        event = {
            "key": identifier(f.id, "fact_"),
            "subject": f.subject,
            "attribute": f.predicate,
            "value": f.obj,
            "sources": [identifier(f.episode_id, "ep_")],
            "effective": calendar(f.t_valid_from),
            "recorded": calendar(f.created_at),
        }
        if f.asserted_by:
            event["actor"] = f.asserted_by.partition(":")[2]
        if f.t_valid_to:
            event["until"] = calendar(f.t_valid_to)
        if f.id in predecessors:
            event["replaces"] = identifier(predecessors[f.id], "fact_")
        out["native"]["events"].append(event)
        extra = meta["objects"][f.id]["ext"].get("ktb", {})
        full = {
            **event,
            **{k: extra[k] for k in ("kind", "qualifiers", "reason", "actor") if k in extra},
        }
        if "target" in extra:
            full["target"] = identifier(extra["target"], "fact_")
        if extra.get("jsonScalar"):
            full["value"] = json.loads(f.obj)
        if (
            extra.get("derivedEnd")
            and f.superseded_by in store.facts
            and f.t_valid_to == store.facts[f.superseded_by].t_valid_from
        ):
            full.pop("until")
        out["agreed"]["events"].append(full)
    return dict(views=out, **meta)


def bridge(source, middle, back, log):
    report = asdict(OMPAdapter.from_omp(source, middle, generator="ktb-bridge/0.2"))
    report["out_dir"] = middle.name
    log["OMPAdapter.from_omp"] = report
    _, log["intermediate"] = receive(middle)
    report = asdict(OMPAdapter.to_omp(middle, back, exported_at=instant()))
    report["out_dir"] = back.name
    log["OMPAdapter.to_omp"] = report

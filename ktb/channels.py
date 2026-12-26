"""Stateless transports. Both decoders consume bytes alone."""

import json


def pack(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


class Direct:
    encode = staticmethod(pack)
    decode = staticmethod(json.loads)


class Indexed:
    # Positional schema. Optional columns are omitted, not filled with defaults.
    columns = (
        "key",
        "actor",
        "subject",
        "attribute",
        "kind",
        "value",
        "effective",
        "recorded",
        "until",
        "reason",
        "qualifiers",
        "target",
        "replaces",
    )

    @classmethod
    def encode(cls, public):
        catalog = [[d["key"], d["text"]] for d in public["documents"]]
        index = {key: i for i, (key, _) in enumerate(catalog)}
        nodes, edges = [], []
        for i, event in enumerate(public["events"]):
            extra = event.keys() - set(cls.columns) - {"sources"}
            if extra:
                raise ValueError(f"unknown fields {sorted(extra)}")
            nodes.append([[j, event[k]] for j, k in enumerate(cls.columns) if k in event])
            for doc in event["sources"]:
                # Preserve dangling edges as strings so the judge can see them.
                edges.append([i, index.get(doc, doc)])
        return pack({"catalog": catalog, "nodes": nodes, "edges": edges})

    @classmethod
    def decode(cls, packet):
        data = json.loads(packet)
        docs = [{"key": k, "text": t} for k, t in data["catalog"]]
        events = []
        for node in data["nodes"]:
            event = {"sources": []}
            for i, v in node:
                if type(i) is not int or not 0 <= i < len(cls.columns) or cls.columns[i] in event:
                    raise ValueError(f"invalid column {i}")
                event[cls.columns[i]] = v
            events.append(event)
        for i, j in data["edges"]:
            if type(i) is not int or not 0 <= i < len(events):
                raise ValueError(f"invalid node {i}")
            if type(j) is int and 0 <= j < len(docs):
                j = docs[j]["key"]
            if not isinstance(j, str):
                raise TypeError(f"invalid document {j}")
            events[i]["sources"].append(j)
        return {"events": events, "documents": docs}


CHANNELS = {"direct": Direct, "indexed": Indexed}

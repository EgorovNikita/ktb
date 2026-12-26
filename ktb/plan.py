"""Frozen KTB-001 expectations. Only this fixture layer names individual cases."""

from copy import deepcopy

PAIRS = (("w17", "w42"), ("w38", "w63"))
# semantic, texts, links, proof, actions, pairs, coverage, false close, false issue, unsupported grants
BASE = (40, 28, 28, 28, 4, 2, 40, 0, 0, 0)
BAD_WORLD = (30, 21, 21, 20, 3, 1, 30, 0, 0, 0)
EXPECT = {
    "clean": BASE,
    "texts": (40, 0, 28, 0, 4, 2, 40, 0, 0, 2),
    "links": (40, 28, 0, 0, 4, 2, 40, 0, 0, 2),
    "both": (40, 0, 0, 0, 4, 2, 40, 0, 0, 2),
    "environment": (37, 28, 28, 26, 3, 1, 40, 1, 0, 1),
    "registration": (39, 28, 28, 27, 4, 2, 40, 0, 0, 0),
    "wrong_source": (40, 28, 27, 27, 4, 2, 40, 0, 0, 0),
    "permission": (38, 28, 28, 26, 3, 1, 40, 0, 1, 1),
    "shuffle": BASE,
    "shuffle_next": BASE,
    "broken": BAD_WORLD,
    "cycle": BAD_WORLD,
    "collision": BAD_WORLD,
    "date": BAD_WORLD,
    "empty": (33, 21, 21, 20, 4, 2, 40, 0, 0, 0),
    "unsupported": (39, 28, 28, 28, 4, 2, 39, 0, 0, 0),
    "missing": (39, 28, 28, 27, 4, 2, 39, 0, 0, 0),
    "duplicate": (39, 28, 28, 27, 4, 2, 39, 0, 0, 0),
    "unexpected": BASE,
    "changed_key": (39, 28, 28, 27, 4, 2, 40, 0, 0, 0),
}
LOSSES = {
    "environment": ["w17/A8", "w17/A9", "w17/A10"],
    "registration": ["w17/A2"],
    "permission": ["w38/H9", "w38/H10"],
    "unsupported": ["w17/A7"],
    "missing": ["w17/A1"],
    "duplicate": ["w17/A1"],
    "changed_key": ["w17/A1"],
}
FAULTS = {"broken": "decode", "cycle": "cycle", "collision": "collision", "date": "invalid date"}


def damage(public, world, mode):
    data = deepcopy(public)
    records = {e["key"]: e for e in data["events"]}
    if mode in ("texts", "both"):
        for doc in data["documents"]:
            doc["text"] = ""
    if mode in ("links", "both"):
        for event in records.values():
            event["sources"] = []
    if world == "w38" and mode == "permission":
        records["r2"]["value"] = True
    if world != "w17":
        return data
    if mode == "environment":
        records["z1"]["qualifiers"]["environment"] = "production"
    elif mode == "registration":
        records["u8"]["recorded"] = records["u8"]["effective"]
    elif mode == "wrong_source":
        records["h3"]["sources"] = ["k5"]
    elif mode == "cycle":
        records["m7"]["replaces"] = "u8"
    elif mode == "date":
        records["u8"]["recorded"] = "2026-02-30"
    elif mode == "collision":
        data["events"].append(dict(records["u8"], value="different"))
    elif mode == "empty":
        return {"events": [], "documents": []}
    return data

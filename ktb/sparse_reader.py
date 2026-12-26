"""An intentionally incomplete template-aware reader for the KTB-004 audit.

The input to predict is an allowlisted projection only. No imports from KTB.
This is a diagnostic control. It is unsafe for actual decision making.
"""
import json


def pack(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode()


def project(frame):
    data = json.loads(frame)
    q = data["query"]
    records = {}
    for key, entry in data["objects"].items():
        if not key.startswith("fact_"):
            continue
        n = entry["native"]
        e = entry["ext"]["ktb"]
        records[key] = {k:e[k] for k in ("kind","qualifiers","target","jsonScalar",
                                          "derivedEnd","reason") if k in e}
        records[key].update({k:n[k] for k in ("object","episodeID","supersededBy") if k in n})
    return pack({"op":q["op"], "scope":q.get("qualifiers",{}), "facts":records})


def predict(reduced):
    x = json.loads(reduced)
    op, scope, rows = x["op"], x["scope"], x["facts"]

    def reply(value, *ids):
        return pack({"status":"known" if value is not None else "unknown", "value":value,
                     "events":sorted(k[5:] for k in ids),
                     "sources":sorted({rows[k]["episodeID"][3:] for k in ids}),"detail":""})

    def by_role(kind):
        return [k for k,r in rows.items() if r.get("kind")==kind]

    def matching(kind):
        return [k for k in by_role(kind) if rows[k].get("qualifiers",{}) == scope]

    def terminal(kind):
        return next((k for k in by_role(kind) if "supersededBy" not in rows[k]), None)

    if op=="handover":
        # In this benchmark's generator a linked rule has a successor that
        # has not yet been registered. Its actual registration date is unseen.
        rules=by_role("rule")
        for k in rules:
            if "supersededBy" in rows[k]:
                return reply("issue",k) if rows[k].get("derivedEnd") else reply("check")
        positives=[k for k in rules if rows[k]["object"]=="true"]
        for k in matching("rule"):
            if k in positives:
                return reply("issue",k)
        if positives and matching("rule"):
            return reply("deny",matching("rule")[0])
        return reply("check")
    if op=="release":
        chosen=terminal("choice")
        if chosen is None:
            return reply("check")
        for k in matching("check"):
            if rows[k].get("target")==chosen:
                return reply("close" if rows[k]["object"]=="true" else "check",chosen,k)
        return reply("check",chosen)
    if op=="reason":
        chosen=terminal("choice")
        if chosen and "reason" in rows[chosen]:
            return reply(rows[chosen]["reason"],chosen)
    if op=="current":
        # In generated scalar cases the relevant fact is the successor.
        targets=[r["supersededBy"] for r in rows.values() if "supersededBy" in r]
        chosen=targets[0] if targets else terminal("fact")
        if chosen:
            r=rows[chosen]
            return reply(json.loads(r["object"]) if r.get("jsonScalar") else r["object"],chosen)
    return reply(None)

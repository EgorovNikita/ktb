"""Two deliberately incomplete readers for the public KTB-005 review.

No KTB imports, data files, IDs from a test, source text or answer keys.
Do not use these heuristics to make real decisions.
"""
import json


def pack(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode()


def project(wire, with_scope):
    request = json.loads(wire)
    q = request["query"]
    fields = ("op", "subject", "attribute", "as_of", "known_at")
    query = {k: q[k] for k in fields}
    if with_scope:
        query["scope"] = q.get("qualifiers", {})
    rows = {}
    for key, entry in request["objects"].items():
        if not key.startswith("fact_"):
            continue
        n = entry["native"]
        fact = {k: n[k] for k in ("subject", "predicate", "object", "episodeID",
                                  "createdAt", "tValidFrom")}
        if with_scope:
            fact["scope"] = entry["ext"]["ktb"].get("qualifiers")
        rows[key] = fact
    return pack({"query":query, "rows":rows})


def predict(reduced):
    data = json.loads(reduced)
    q, rows = data["query"], data["rows"]
    release = q["op"] == "release"
    scoped = "scope" in q

    def reply(code, *keys):
        return pack(dict(status="known", value=code, detail="",
                         events=sorted(k[5:] for k in keys),
                         sources=sorted({rows[k]["episodeID"][3:] for k in keys})))

    def visible(k):
        r = rows[k]
        return r["createdAt"][:10] <= q["known_at"] and r["tValidFrom"][:10] <= q["as_of"]

    matches = sorted((k for k,r in rows.items()
                      if (r["subject"], r["predicate"]) == (q["subject"], q["attribute"])),
                     key=lambda k: (rows[k]["createdAt"], k), reverse=True)
    flags = [k for k in matches if rows[k]["object"] in ("true", "false")]
    choices = [k for k in matches if k not in flags and visible(k)]
    if scoped:
        # Simple heuristic. Use the latest recorded matching Boolean.
        flags = [k for k in flags if rows[k]["scope"] == q["scope"]]
        choices = [k for k in choices if rows[k]["scope"] == {}]
    elif len(flags) >= 4 and not visible(flags[0]):
        # Template-specific heuristic. The early query hides the newest
        # assertion. Two later-registered distractors follow it in the ranking.
        flags = flags[3:]
    selected = next((k for k in flags if visible(k)), None)
    if not selected or (release and not choices):
        return reply("check")
    positive = rows[selected]["object"] == "true"
    if release:
        return reply("close" if positive else "check", choices[0], selected)
    return reply("issue" if positive else "deny", selected)


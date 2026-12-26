"""Fresh synthetic pairs. The construction ledger fixes the oracle before import."""

from datetime import date, timedelta

from .model import History, canonical, unique
from .physical import require

FAMILIES = {
    "unscoped_or_restricted": "qualifiers",
    "local_allocation": "qualifiers",
    "actual_target": "target",
    "end_known_in_advance": "derivedEnd",
    "authority": "kind",
    "scalar_identity": "jsonScalar",
    "recorded_reason": "reason",
    "check_scope": "qualifiers",
}


def generate(name, rng):
    def token():
        return f"{rng.getrandbits(96):024x}"

    origin = date(2025, 1, 1) + timedelta(days=rng.randrange(900))

    def day(n):
        return (origin + timedelta(days=n)).isoformat()

    subject, attr = token(), token()
    op = {
        "actual_target": "release",
        "check_scope": "release",
        "scalar_identity": "current",
        "recorded_reason": "reason",
    }.get(name, "handover")
    q = {"op": op, "subject": subject, "attribute": attr, "as_of": day(10), "known_at": day(10)}
    field = "environment" if op == "release" else "recipient"
    match, other = {field: token()}, {field: token()}
    if op in ("release", "handover") and name != "unscoped_or_restricted":
        q["qualifiers"] = match
    values = [token() for _ in range(4)]
    scalar = rng.choice([False, True, 0, rng.randrange(1, 10000)])
    start, middle, late = rng.randint(0, 2), rng.randint(3, 5), rng.randint(6, 9)
    ids = [token() for _ in range(7)]
    docs = [{"key": token(), "text": "Local register entry " + token() + "."} for _ in ids]
    order = list(range(3 + rng.randrange(5)))
    rng.shuffle(order)
    doc_order = rng.sample(order, len(order))

    # One side may grant a request or select a specific type. Randomise the
    # position of both the evidence and the alternatives independently.
    def side(bit):
        rows = {}

        def put(i, kind, value, when, **fields):
            actor = {"rule": "manager", "check": "probe"}.get(kind, "owner")
            rows[i] = dict(
                key=ids[i],
                subject=subject,
                attribute=attr,
                kind=kind,
                value=value,
                actor=actor,
                effective=day(when),
                recorded=day(when),
                sources=[docs[i]["key"]],
                **fields,
            )

        if name == "unscoped_or_restricted":
            put(0, "rule", True, start, qualifiers=other if bit else {})
            put(1, "rule", False, middle, qualifiers=match)
            result = ("check", []) if bit else ("issue", [0])
        elif name == "local_allocation":
            put(0, "rule", True, start, qualifiers=match if bit else other)
            put(1, "rule", False, middle, qualifiers=other if bit else match)
            result = ("issue", [0]) if bit else ("deny", [1])
        elif name == "actual_target":
            put(0, "choice", values[0], start)
            put(1, "choice", values[1], middle, replaces=ids[0])
            put(2, "check", True, late, target=ids[bit], qualifiers=match)
            result = ("close", [1, 2]) if bit else ("check", [1])
        elif name == "end_known_in_advance":
            put(0, "rule", True, start, qualifiers=match)
            if bit:
                rows[0]["until"] = day(late)
            put(1, "rule", False, late, replaces=ids[0], qualifiers=match)
            rows[1]["recorded"] = day(12)
            result = ("check", []) if bit else ("issue", [0])
        elif name == "authority":
            put(0, "rule" if bit else "fact", True, middle, qualifiers=match)
            rows[0]["actor"] = "manager"
            put(1, "rule", False, start, qualifiers=match, until=day(middle))
            result = ("issue", [0]) if bit else ("check", [])
        elif name == "scalar_identity":
            put(0, "fact", values[2], start)
            value = canonical(scalar) if bit else scalar
            put(1, "fact", value, middle, replaces=ids[0])
            result = value, [1]
        elif name == "recorded_reason":
            put(0, "choice", values[2], start, reason=values[3])
            put(1, "choice", values[3], middle, reason=values[bit], replaces=ids[0])
            result = values[bit], [1]
        elif name == "check_scope":
            put(0, "choice", values[0], start)
            put(1, "check", True, late, target=ids[0], qualifiers=match if bit else other)
            put(2, "check", False, late, target=ids[0], qualifiers=other if bit else match)
            result = ("close", [0, 1]) if bit else ("check", [0, 2])
        else:
            raise ValueError("unknown construction")
        for i in order:
            if i not in rows:
                put(i, "fact", values[i % 4], start)
                rows[i]["subject"] = ids[i]
        value, proof = result
        return {
            "public": {"events": [rows[i] for i in order], "documents": [docs[i] for i in doc_order]},
            "expected": {"status": "known", "value": value, "sources": [docs[i]["key"] for i in proof]},
        }

    return {
        "name": name,
        "omitted_extension": FAMILIES[name],
        "query": q,
        "alternatives": [side(i) for i in rng.sample([0, 1], 2)],
    }


def validate(pair):
    """Check construction constraints independently of the answer function."""
    q = pair["query"]
    a, b = pair["alternatives"]
    field = pair["omitted_extension"]
    require(field == FAMILIES[pair["name"]], "family field")
    require(a["public"]["documents"] == b["public"]["documents"], "document drift")
    require(canonical(a["expected"]["value"]) != canonical(b["expected"]["value"]), "compatible keys")
    for x in (a, b):
        public = x["public"]
        h = History.parse(public)
        rows = unique(public["events"])
        require(
            len(rows) == len(h.documents) == len(public["events"]) == len(public["documents"]),
            "duplicate ID",
        )
        require({e["sources"][0] for e in rows.values()} == h.documents.keys(), "source inventory")
        for e in rows.values():
            if e["kind"] == "check":
                require(rows[e["target"]]["kind"] == "choice", "invalid check")
            if "replaces" in e:
                old = rows[e["replaces"]]
                require(
                    old["effective"] < e["effective"]
                    and all(
                        old.get(k) == e.get(k) for k in ("subject", "attribute", "kind", "qualifiers")
                    ),
                    "invalid predecessor",
                )
        visible = [
            e
            for e in rows.values()
            if e["subject"] == q["subject"]
            and e["attribute"] == q["attribute"]
            and e["effective"] <= q["as_of"]
            and e["recorded"] <= q["known_at"]
        ]
        retired = {e.get("replaces") for e in visible}
        eligible = [
            e for e in visible if e["key"] not in retired and e.get("until", "9999") > q["as_of"]
        ]
        scoped = [e for e in eligible if e.get("qualifiers", {}) == q.get("qualifiers", {})]
        if q["op"] == "handover":
            proof = [e for e in scoped if e["kind"] == "rule"]
            require(len(proof) <= 1, "ambiguous rule")
            value = ("issue" if proof[0]["value"] else "deny") if proof else "check"
        elif q["op"] == "release":
            [choice] = [e for e in eligible if e["kind"] == "choice"]
            checks = [e for e in scoped if e.get("target") == choice["key"]]
            require(len(checks) <= 1, "ambiguous check")
            proof = [choice, *checks]
            value = "close" if checks and checks[0]["value"] is True else "check"
        else:
            [record] = scoped
            proof = [record]
            value = record["reason" if q["op"] == "reason" else "value"]
        expected = x["expected"]
        require(
            expected["status"] == "known"
            and canonical(value) == canonical(expected["value"])
            and sorted(expected["sources"]) == sorted(e["sources"][0] for e in proof),
            "oracle disagreement",
        )

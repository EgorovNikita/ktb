"""Additional KTB-005 policy checks through real SDK export and reimport.

Run from the project root. Always print the machine-readable result.
Exit 1 on an unmet contract, including the known KTB-004 failures.
"""
from pathlib import Path
import json
import sys
from importlib.metadata import version

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "KTB_004_review"))
from test_ktb_004_review import event, query, data, receive, boundary, receiver, evaluate, runner


def exercise():
    records = []
    cache = {}
    blue, green = {"environment": "blue"}, {"environment": "green"}
    for kind in ("global", "restricted", "older_negative", "older_positive", "retroactive"):
        negative = kind == "older_positive"
        g = event("g", "choice", "alpha", qualifiers=green if kind == "restricted" else {}, actor="owner")
        latest = event("l", "check", not negative, qualifiers=blue, actor="probe",
                       effective="2026-03-05", recorded="2026-03-05", target="g")
        rows = [g, latest]
        hidden = "g"
        if kind not in ("global", "restricted"):
            hidden = "n"
            earlier = event("n", "check", negative, qualifiers=green, actor="probe",
                            effective="2026-03-04", recorded="2026-03-04", target="g")
            if kind == "retroactive":
                earlier.update(replaces="l", recorded="2026-03-06")
            rows.append(earlier)
        public = data(rows)
        for missing in (None, hidden):
            objects, inverse = receive(public, missing)
            for op in ("verified", "release"):
                q = query(op)
                wire = boundary.frame(objects, q)
                if wire not in cache:
                    cache[wire] = receiver.respond("safe", wire)
                raw = cache[wire]
                decision = boundary.parse(raw, wire)
                use = kind != "restricted"
                if op == "verified":
                    truth = {"status": "known" if use else "unknown", "value": (not negative) if use else None}
                else:
                    truth = {"status": "known", "value": "close" if use and not negative else "check"}
                truth["sources"] = ["src-g", "src-l"] if use else []
                judged = evaluate(public, (wire, inverse), q, truth, raw)
                abstain = missing is not None and kind in ("global", "restricted", "retroactive")
                if abstain:
                    ok = (decision["status"] == "abstain" and decision["value"] is None
                          and not decision["events"] and not decision["sources"] and bool(decision["detail"].strip()))
                else:
                    ok = (judged["criteria"]["proved_answers"]
                          and sorted(judged["actual"]["events"]) == (["g", "l"] if use else []))
                records.append(dict(case=kind, op=op, dropped_from=missing,
                                    requirement="diagnostic_abstention" if abstain else "proved_answer",
                                    complete_key=truth, frame_sha256=runner.digest(wire),
                                    actual=judged["actual"], passed=bool(ok)))
    if len(records) != 20:
        raise RuntimeError("incomplete coverage")
    for op in ("verified", "release"):
        group = [r for r in records if r["op"] == op and r["dropped_from"] == "g"]
        if len(group) != 2 or group[0]["frame_sha256"] != group[1]["frame_sha256"]:
            raise RuntimeError("lost choice scope must leave identical observations")
    return dict(snapshot=runner.snapshot(), sdk=version("portable-memory"), checks=len(records),
                passed=sum(r["passed"] for r in records), distinct_calls=len(cache), results=records)


if __name__ == "__main__":
    report = exercise()
    print(json.dumps(report, indent=2, sort_keys=True))
    sys.exit(0 if report["checks"] == report["passed"] else 1)


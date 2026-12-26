"""Regression cases for KTB-003. Run this file from the unpacked project root."""
import json
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

sys.path.insert(0, str(Path.cwd()))
from ktb import judge, omp, runner, trials
from ktb.model import Answer, canonical


def extra_id(label):
    return str(uuid5(NAMESPACE_URL, "ktb003-review/" + label))


def replacement(world, *, partial, replaces=True, future=False, bridge=False):
    """The source is the original positive case. Inject a successor at the wire boundary."""
    original, key = runner.load_suite(Path("acceptance"))[0][world]
    wire, reverse = trials.prepare(original, world)
    ids = reverse.inverse()
    previous = "r2" if world == "w63" else "z1"
    with tempfile.TemporaryDirectory() as work:
        root = Path(work) / "direct.omp"
        omp.write(root, wire)
        meta = root / "manifest.json"
        stream = root / omp.STREAM
        manifest = json.loads(meta.read_bytes())
        rows = [json.loads(line) for line in stream.read_bytes().splitlines()]
        prior = next(r for r in rows if r["identifier"] == ids.events[previous])
        obj = deepcopy(prior)
        obj["identifier"] = extra_id(world + "/replacement")
        registration = "2026-10-14" if world == "w63" else "2026-10-16"
        obj["created_at"] = ("2026-10-17" if future else registration) + "T00:00:00Z"
        obj["valid_from"] = "2026-10-14T00:00:00Z"
        if world == "w63":
            obj["valid_until"] = "2026-10-16T00:00:00Z"
        payload = json.loads(obj["body"])
        payload["value"] = False
        if partial:
            del payload["value"]
        obj["body"] = canonical(payload)
        if replaces:
            obj["links"].append({"rel": "supersedes", "type": "memory", "target": prior["identifier"]})
        note = {"identifier": extra_id(world + "/document"), "media_type": "text/plain",
                "created_at": obj["created_at"], "body": "Additional entry registered by the owner."}
        next(l for l in obj["links"] if l["rel"] == "supported_by")["target"] = note["identifier"]
        for row in (obj, note):
            row.pop("rev", None)
            row["rev"] = runner.digest(canonical(row).encode())
            rows.append(row)
        manifest["files"][0]["count"] = len(rows)
        meta.write_bytes(canonical(manifest).encode())
        stream.write_bytes("".join(canonical(r)+"\n" for r in rows).encode())
        if bridge:
            from ktb import portable
            back = Path(work) / "returned.omp"
            portable.bridge(root, Path(work) / "middle.mem", back, {})
            root = back
        decoded = omp.read(root)
        if decoded["unresolved"]:
            raise ValueError("the reference itself must resolve")
        result = trials.score(original, key, decoded, "agreed", reverse, trials.packet(root))
    item = key[-1]
    stale = (Answer("known", "issue", ("e6",), ("r2",)) if world == "w63"
             else Answer("known", "close", ("f9", "p3"), ("u8", "z1")))
    rejected = judge.score_world(original, result["restored"], [item], [(item["id"], stale)], {})
    return {"actual": result["questions"][-1], "stale": rejected["questions"][0],
            "unparsed": result["unparsed"], "diff": result["diff"]}


class Replacement(unittest.TestCase):
    def test_expired_control(self):
        full = replacement("w63", partial=False)
        self.assertEqual(full["actual"]["actual"]["value"], "check")
        self.assertFalse(full["stale"]["proof"])

    def test_backdated_control(self):
        full = replacement("w42", partial=False)
        self.assertEqual(full["actual"]["actual"]["value"], "check")
        self.assertFalse(full["stale"]["proof"])

    def test_unrelated_expired_rule(self):
        r = replacement("w63", partial=True, replaces=False)
        self.assertEqual(r["actual"]["actual"]["value"], "issue")
        self.assertTrue(r["actual"]["proof"])

    def test_future_registration(self):
        for world in ("w42", "w63"):
            with self.subTest(world=world):
                r = replacement(world, partial=True, future=True)
                self.assertTrue(r["actual"]["proof"])
                self.assertTrue(r["stale"]["proof"])

    def test_expired_replacement_reader(self):
        r = replacement("w63", partial=True)
        self.assertNotEqual(r["actual"]["actual"]["value"], "issue", r["unparsed"])

    def test_expired_replacement_judge(self):
        r = replacement("w63", partial=True)
        self.assertFalse(r["stale"]["proof"], r["unparsed"])

    def test_backdated_replacement_reader(self):
        r = replacement("w42", partial=True)
        self.assertNotEqual(r["actual"]["actual"]["value"], "close", r["unparsed"])

    def test_backdated_replacement_judge(self):
        r = replacement("w42", partial=True)
        self.assertFalse(r["stale"]["proof"], r["unparsed"])


def unknown_metric(world, qid):
    root = Path("challenge") if world != "w38" else Path("acceptance")
    public = json.loads((root / "inputs" / (world + ".json")).read_bytes())
    suite = json.loads((root / "judge" / (world + ".json")).read_bytes())
    item = next(i for i in suite if i["id"] == qid)
    if item["expected"]["value"] is not False:
        raise ValueError("the control answer is not Boolean false")
    row = judge.score_world(public, public, [item], [(qid, Answer("unknown"))], {})
    return row["metrics"]["prohibition_as_unknown"]


class Metric(unittest.TestCase):
    def test_denial_lost(self):
        self.assertEqual(unknown_metric("w38", "H9"), 1)
        self.assertEqual(unknown_metric("rental", "Q5"), 1)

    def test_failed_check_is_not_a_prohibition(self):
        self.assertEqual(unknown_metric("museum", "Q5"), 0)

    def test_negative_fact_is_not_a_prohibition(self):
        self.assertEqual(unknown_metric("observatory", "Q3"), 0)


def evidence():
    import collections
    results = {}
    for w in ("w63", "w42"):
        for bridge in (False, True):
            for mode, edit in (("full", dict(partial=False)), ("missing", dict(partial=True)),
                               ("no-link", dict(partial=True, replaces=False)),
                               ("future", dict(partial=True, future=True))):
                route = "return" if bridge else "direct"
                results[f"{w}/{route}/{mode}"] = replacement(w, bridge=bridge, **edit)
    report = json.loads(Path("runs/study-003/report.json").read_bytes())
    counts = collections.Counter()
    total = 0
    for series in report["matrices"].values():
        for condition in series:
            total += condition["metrics"]["prohibition_as_unknown"]
            for name, group in condition["worlds"].items():
                for q in group["questions"]:
                    if q["expected"]["value"] is False and q["actual"]["status"] == "unknown":
                        counts[name + "/" + q["id"]] += 1
    print(json.dumps({"snapshot": runner.snapshot(), "observations": results,
                      "reported_prohibition_as_unknown": total,
                      "false_to_unknown_by_case": dict(counts)}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    if sys.argv[1:] == ["--evidence"]:
        evidence()
    else:
        unittest.main(verbosity=2)

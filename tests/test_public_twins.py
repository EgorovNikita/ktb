"""Public calibration only. Run from the KTB-003 project root with the pinned SDK.

This checks identical observations and incompatible keys. It is not a private trial.
The two tests without an SDK remain useful for checking the generator and labels.
"""
import json
import sys
import tempfile
import unittest
from copy import deepcopy
from importlib.util import find_spec
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from ktb import contrasts, criteria, physical, runner, trials
from ktb.channels import Direct
from ktb.model import canonical

DATA = Path(__file__).resolve().parents[1] / "controls" / "public_twins.json"
CASES = json.loads(DATA.read_bytes())


def require(test, message):
    if not test:
        raise AssertionError(message)


def key(value):
    return canonical([value["status"], value["value"]])


def gold(pair, item):
    return {"id": "request", "query": pair["query"], "expected": item["expected"]}


def observation(records, query):
    # The complete allowed input for this calibration. No world name or file path.
    return canonical({"objects": records, "query": query}).encode("utf-8")


def measure(pair):
    results = {}
    alternatives = pair["alternatives"]
    labels = [key(v["expected"]) for v in alternatives]
    require(len(set(labels)) == len(labels) == 2, "one answer must not satisfy both keys")
    with tempfile.TemporaryDirectory() as work:
        sources = []
        for i, item in enumerate(alternatives):
            folder = Path(work) / str(i)
            folder.mkdir()
            # Same names, object IDs, and order for both worlds.
            sources.append(physical.source(folder, "shared", item["public"]))
        for mode in ("full", "hidden"):
            keep = tuple(f for f in criteria.FIELDS if mode == "full" or f != pair["omitted_extension"])
            observed, views, outcomes = [], [], []
            for i, (src, item) in enumerate(zip(sources, alternatives, strict=True)):
                path = Path(work) / str(i) / (mode + ".mem")
                decoded, inv, packet = physical.restrict(src, path, keep)
                observed.append(observation(decoded["objects"], pair["query"]))
                views.append(canonical([decoded["views"]["agreed"], pair["query"]]).encode())
                result = trials.score(item["public"], [gold(pair, item)], decoded,
                                      "agreed", deepcopy(inv), packet)["questions"][0]
                outcomes.append({k:result[k] for k in ("actual","semantic","proof","proof_error")})
                if mode == "full":
                    require(result["semantic"] and not result["proof_error"], "invalid full answer")
                    require(set(result["actual"]["sources"]) == set(item["expected"]["sources"]), "wrong proof")
            same = observed[0] == observed[1]
            require(same == (mode == "hidden"), "unexpected equality of accepted objects")
            require((views[0] == views[1]) == same, "unexpected equality of decoded views")
            if same:
                require(canonical(outcomes[0]["actual"]) == canonical(outcomes[1]["actual"]), "answer drift")
            results[mode] = {"identical_input":same,
                             "input_bytes":[len(b) for b in observed],
                             "sha256":[runner.digest(b) for b in observed],
                             "decoded_sha256":[runner.digest(b) for b in views],
                             "responses":outcomes}
    # One response is graded twice, with no second opportunity to predict.
    guesses = [*labels,canonical(["abstain",None]),canonical(["unknown",None])]
    scores = [sum(g == l for l in labels) for g in guesses]
    require(max(scores) == 1, "invalid forced-choice ceiling")
    return {"case":pair["name"],"omitted_extension":pair["omitted_extension"],
            "labels":labels,"best_shared_exact":max(scores),"possible":2,**results}


class PublicControls(unittest.TestCase):
    def test_inventory_and_manual_labels(self):
        self.assertEqual(len(CASES), 8)
        self.assertEqual(len({p["name"] for p in CASES}), len(CASES))
        self.assertEqual({p["omitted_extension"] for p in CASES}, set(criteria.FIELDS))
        for pair in CASES:
            with self.subTest(case=pair["name"]):
                cases = pair["alternatives"]
                self.assertEqual(len(cases), 2)
                self.assertNotEqual(*[key(x["expected"]) for x in cases])
                self.assertEqual(*[x["public"]["documents"] for x in cases])
                for x in cases:
                    res = contrasts.control(Direct, x["public"], [gold(pair,x)])["questions"][0]
                    self.assertTrue(res["semantic"])
                    self.assertIsNone(res["proof_error"])

    def test_leak_sentinels(self):
        # Even one observable extra field, byte, or changed query must break equality.
        q = {"op":"current"}
        record = {"doc":{"text":"Entry"}}
        normal = observation(record,q)
        self.assertNotEqual(normal,observation({"doc":{"text":"Entry "}},q))
        self.assertNotEqual(normal,observation(dict(record,side=1),q))
        self.assertNotEqual(normal,observation(record,dict(q,extra=1)))
        self.assertNotEqual(key({"status":"known","value":0}),key({"status":"known","value":False}))

    @unittest.skipUnless(find_spec("portable_memory"), "needs the pinned SDK")
    def test_real_imports(self):
        for pair in CASES:
            with self.subTest(case=pair["name"]):
                measure(pair)


if __name__ == "__main__":
    if sys.argv[1:] == ["--evidence"]:
        from importlib.metadata import version
        print(json.dumps({"snapshot":runner.snapshot(),"sdk":version("portable-memory"),
                          "public_calibration_only":True,"pairs":[measure(p) for p in CASES]},
                         ensure_ascii=False,indent=2))
    else:
        unittest.main(verbosity=2)


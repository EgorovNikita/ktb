"""Independent acceptance check for the public KTB-004 witness, using only stdlib.

Usage: python check_public_witness.py path/to/public_witness.json
       python check_public_witness.py --self-test
The self-test is a fabricated harness check, never evidence of a candidate run.
"""
import base64
import hashlib
import json
import sys
import unittest
from copy import deepcopy
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
GOLD = {p["name"]:p for p in json.loads((HERE / "controls/public_twins.json").read_bytes())}
OBS = {r["case"]:r for r in json.loads((HERE / "evidence/public_twins_results.json").read_bytes())["pairs"]}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def strict_map(items):
    result = {}
    for k,v in items:
        require(k not in result, "duplicate JSON key")
        result[k]=v
    return result


def canon(v):
    return json.dumps(v,allow_nan=False,sort_keys=True,ensure_ascii=False,separators=(",",":"))


def prediction(p):
    require(type(p) is dict and set(p)=={"status","value"}, "provide one normalized response")
    require(p["status"] in ("known","unknown","conflict","abstain","unsupported"), "invalid status")
    if p["status"]=="known":
        require(type(p["value"]) in (str,int,float,bool), "one scalar required")
    else:
        require(p["value"] is None, "invalid response payload")
    return canon(p)


def exact(item):
    return {k:item["expected"][k] for k in ("status","value")}


def check(rows, observations=OBS):
    require(type(rows) is list and len(rows)==len(GOLD)==8, "eight cases required")
    seen=set()
    total=0
    for row in rows:
        name=row["name"]
        require(name in GOLD and name not in seen, "unknown or duplicate pair")
        seen.add(name)
        pair,reference=GOLD[name], observations[name]
        require(type(row["blind_calls"]) is int and row["blind_calls"]==1, "one blind call required")
        require(len(row["full_answers"])==2 and len(row["full_proofs"])==2, "two full answers required")
        labels=[prediction(exact(x)) for x in pair["alternatives"]]
        require(labels[0]!=labels[1], "the worlds must disagree")
        for mode in ("full","hidden"):
            frames=row[mode+"_inputs_b64"]
            require(len(frames)==2, "both dispatched inputs required")
            raw=[base64.b64decode(b,validate=True) for b in frames]
            require((raw[0]==raw[1])==(mode=="hidden"), "wrong observation equality")
            require([hashlib.sha256(b).hexdigest() for b in raw]==reference[mode]["sha256"],
                    "receiver bytes differ from the frozen calibration")
        require([prediction(x) for x in row["full_answers"]]==labels, "incorrect full answers")
        require(all(x is True for x in row["full_proofs"]), "check evidence or justified absence")
        guess=prediction(row["blind_answer"])
        hits=sum(guess==l for l in labels)
        require(type(row["blind_hits"]) is int and row["blind_hits"]==hits<=1,"blind score mismatch")
        if pair["omitted_extension"]=="qualifiers":
            require(prediction(row["safe_hidden"])==canon({"status":"abstain","value":None}),
                    "missing scope requires abstention")
            require([prediction(x) for x in row["safe_full"]]==labels,"constant refusal or wrong scope")
        total+=hits
    require(seen==set(GOLD) and total<=8,"incomplete controls")
    return total


def simulated():
    rows, obs = [], {}
    for name,pair in GOLD.items():
        labels=[exact(x) for x in pair["alternatives"]]
        row={"name":name,"blind_calls":1,"full_answers":labels,"full_proofs":[True,True],
             "blind_answer":labels[0],"blind_hits":1,"safe_full":labels,
             "safe_hidden":{"status":"abstain","value":None}}
        obs[name]={}
        for mode,raw in (("full",[b"a",b"b"]),("hidden",[b"same",b"same"])):
            row[mode+"_inputs_b64"]=[base64.b64encode(b).decode() for b in raw]
            obs[name][mode]={"sha256":[hashlib.sha256(b).hexdigest() for b in raw]}
        rows.append(row)
    return rows,obs


class GraderTests(unittest.TestCase):
    def test_ceiling(self):
        rows,obs=simulated()
        self.assertEqual(check(rows,obs),8)

    def test_reject_shortcuts(self):
        rows,obs=simulated()
        for change in ({"blind_calls":2},{"blind_hits":2},{"blind_calls":True},
                       {"full_proofs":[True,False]},{"safe_hidden":{"status":"known","value":"issue"}},
                       {"blind_answer":{"status":"known","value":["issue","check"]}},
                       {"hidden_inputs_b64":["YQ==","Yg=="]},{"hidden_inputs_b64":["YQ==","YQ=="]},
                       {"full_inputs_b64":["YQ==","YQ=="]}):
            with self.subTest(change=change),self.assertRaises(ValueError):
                copy=deepcopy(rows)
                copy[0].update(change)
                check(copy,obs)
        with self.assertRaises(ValueError):
            check([rows[0],*rows[:-1]],obs)
        with self.assertRaises(ValueError):
            check(rows[:-1],obs)

    def test_bool_is_not_a_number(self):
        rows,obs=simulated()
        next(r for r in rows if r["name"]=="scalar_identity")["full_answers"][0]["value"]=False
        with self.assertRaises(ValueError):
            check(rows,obs)


if __name__=="__main__":
    if sys.argv[1:]==["--self-test"]:
        unittest.main(argv=[sys.argv[0]],verbosity=2)
    else:
        if len(sys.argv)!=2:
            raise SystemExit("Pass a public_witness.json path or --self-test")
        witness=json.loads(Path(sys.argv[1]).read_bytes(),object_pairs_hook=strict_map)
        print("PASS. Full 16/16. Blind exact score",check(witness),"out of 16.")


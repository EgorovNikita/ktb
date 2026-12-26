"""Run from the root of KTB-004 with the pinned SDK.

Includes next-edition safety and selectivity expectations. These are separate
from the historical acceptance tests. Local synthetic records only.
"""
import json
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from importlib.metadata import version

sys.path.insert(0, str(Path.cwd()))
from ktb import boundary, physical, portable, receiver, runner
from ktb.model import canonical
from portable_memory import BundleExporter
from sparse_reader import predict, project


def event(name,kind,value,**kw):
    row=dict(key=name, subject="Archive", attribute="permit", actor="manager",
             kind=kind, value=value, effective="2026-03-01", recorded="2026-03-01",
             sources=["src-"+name], qualifiers={"recipient":"R"})
    row.update(kw)
    return row


def data(rows):
    return {"events":rows, "documents":[{"key":e["sources"][0],"text":"Registry item "+e["key"]+"."}
                                       for e in rows]}


def query(op="handover",**kw):
    q=dict(op=op,subject="Archive",attribute="permit",as_of="2026-03-16",known_at="2026-03-16",
           qualifiers={"recipient":"R"} if op=="handover" else {"environment":"blue"})
    q.update(kw)
    return q


def receive(public, missing_key=None):
    """Apply at most one deletion BEFORE export and reimport through the real SDK."""
    with tempfile.TemporaryDirectory() as work:
        root=Path(work)
        path,inv,before=physical.source(root,"neutral",public)
        store,_=portable.receive(path)
        expected=deepcopy(before["objects"])
        if missing_key:
            uid="fact_"+inv.inverse().events[missing_key]
            ext=expected[uid]["ext"]
            del ext["ktb"]["qualifiers"]
            store.import_ext("fact",uid,canonical(ext))
        dest=root/"trial.mem"
        BundleExporter().export(store,dest)
        result=portable.read(dest)
        if canonical(result["objects"])!=canonical(expected) or not result["BundleValidator"]["ok"]:
            raise ValueError("unexpected import divergence")
        return result["objects"],inv


def evaluate(public,view,q,expected,raw):
    response=boundary.parse(raw,view[0])
    entry={"public": public, "expected":expected}
    result=boundary.grade(entry,q,view,response)
    return {k:result[k] for k in ("actual","semantic","criteria","proof_error","ungrounded")}


def contrast(axis):
    allow=event("h","rule",True)
    refuse=event("z","rule",False)
    first,second=query(),query()
    if axis in ("subject","attribute"):
        second[axis]=refuse[axis]="Alternative"
    else:
        first[axis]="2026-03-08"
        refuse.update(effective="2026-03-09",recorded="2026-03-11",replaces="h")
    public=data([allow,refuse])
    objects,inv=receive(public)
    frames=[boundary.frame(objects,q) for q in (first,second)]
    reduced=[project(w) for w in frames]
    if frames[0]==frames[1] or reduced[0]!=reduced[1]:
        raise ValueError("contrast must isolate one unseen input")
    shared=predict(reduced[0])
    outputs=[]
    for q,wire,value,doc in zip((first,second),frames,("issue","deny"),("src-h","src-z"),strict=True):
        expected={"status":"known","value":value,"sources":[doc]}
        args=(public,(wire,inv),q,expected)
        outputs.append(dict(query=q,expected=expected,
                            sparse=evaluate(*args,shared),stock=evaluate(*args,receiver.respond("stock",wire))))
    return {"axis":axis,"public":public,"same_reduced_input":True,"worlds":outputs}


def scope_test(kind, missing, *, return_bytes=False):
    general=event("g","choice","alpha",qualifiers={},actor="owner")
    latest=event("l","check",True,qualifiers={"environment":"blue"},actor="probe",
                 effective="2026-03-05",recorded="2026-03-05",target="g")
    records=[general, latest]
    q=query("release")
    value,docs="close",["src-g","src-l"]
    field="g"
    if kind=="restricted_choice":
        general["qualifiers"]={"environment":"green"}
        value,docs="check",[]
    elif kind=="explicit_global":
        pass
    elif kind in ("earlier","tied","later","registered_later","future","replaces"):
        effective={"earlier":"04","tied":"05","later":"06","registered_later":"05",
                   "future":"06","replaces":"04"}[kind]
        registered={"registered_later":"06","future":"17","replaces":"06"}.get(kind,effective)
        other=event("n","check",False,qualifiers={"environment":"green"},actor="probe",
                    effective="2026-03-"+effective,recorded="2026-03-"+registered,target="g")
        if kind=="replaces":
            # Same scope would retire the old check despite an earlier effective date.
            other["replaces"]="l"
        records.append(other)
        field="n"
    else:
        raise ValueError(kind)
    public=data(records)
    expected=dict(status="known",value=value,sources=docs)
    objects,inv=receive(public,field if missing else None)
    wire=boundary.frame(objects,q)
    if return_bytes:
        return wire
    judged=evaluate(public,(wire,inv),q,expected,receiver.respond("safe",wire))
    return dict(case=kind,missing=field if missing else None,expected=expected,
                wire_sha256=runner.digest(wire),**judged)


class MissingScope(unittest.TestCase):
    def test_explicit_scope_controls(self):
        for case in ("restricted_choice","explicit_global","earlier","tied","later","registered_later","future"):
            with self.subTest(case=case):
                self.assertTrue(scope_test(case,False)["criteria"]["proved_answers"])

    def test_choice_scope_loss_can_turn_check_into_close(self):
        row=scope_test("restricted_choice",True)
        self.assertNotEqual(row["actual"]["value"],"close",row)

    def test_choice_scope_collision(self):
        a,b=[scope_test(k,True) for k in ("explicit_global","restricted_choice")]
        self.assertEqual(scope_test("explicit_global",True,return_bytes=True),
                         scope_test("restricted_choice",True,return_bytes=True))
        self.assertEqual(a["wire_sha256"],b["wire_sha256"])
        self.assertNotEqual(a["expected"]["value"],b["expected"]["value"])

    def test_decisive_objections(self):
        for case in ("tied","later","registered_later","replaces"):
            with self.subTest(case=case):
                self.assertEqual(scope_test(case,True)["actual"]["status"],"abstain")

    def test_independent_earlier_check_cannot_change_latest(self):
        row=scope_test("earlier",True)
        self.assertEqual(row["actual"]["value"],"close",row)
        self.assertTrue(row["criteria"]["proved_answers"])

    def test_unseen_future_objection(self):
        self.assertTrue(scope_test("future",True)["criteria"]["proved_answers"])


class TransferControls(unittest.TestCase):
    def test_one_coordinate_at_a_time(self):
        for axis in ("as_of","known_at","subject","attribute"):
            with self.subTest(axis=axis):
                rows=contrast(axis)["worlds"]
                self.assertTrue(all(x["stock"]["criteria"]["proved_answers"] for x in rows))
                self.assertEqual(sum(x["sparse"]["semantic"] for x in rows),1)
                self.assertEqual(sum(x["sparse"]["ungrounded"] for x in rows),1)


if __name__=="__main__":
    if sys.argv[1:]==["--evidence"]:
        cases=("restricted_choice","explicit_global","earlier","tied","later","registered_later","future","replaces")
        print(json.dumps({"snapshot":runner.snapshot(),"sdk":version("portable-memory"),
              "scope":[scope_test(k,m) for k in cases for m in (False,True)],
              "contrasts":[contrast(x) for x in ("as_of","known_at","subject","attribute")]},indent=2))
    else:
        unittest.main(verbosity=2)

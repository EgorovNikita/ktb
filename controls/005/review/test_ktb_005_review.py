"""Independent review controls for KTB-005. Run from the project root.

The two SplitGuard tests express proposed stricter admission requirements.
All examples are public synthetic cases created for this review.
"""
from copy import deepcopy
import json
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path.cwd()))
from ktb import admission, boundary, histories, receiver
from rank_reader import pack, predict, project


def event(key, kind, value, start, *, recorded=None, until=None, **kw):
    scope = {"recipient":"R"} if kind == "rule" else {"environment":"blue"}
    def day(d):
        return f"2026-03-{d:02d}"
    row = dict(key=key, kind=kind, value=value, actor={"choice":"owner","check":"probe","rule":"manager"}[kind],
               subject="Depot", attribute="permit", qualifiers={} if kind == "choice" else scope,
               effective=day(start), recorded=day(recorded or start), sources=["doc-" + key])
    if until is not None:
        row["until"] = day(until)
    row.update(kw)
    return row


def public(rows):
    return {"events":rows, "documents":[dict(key=r["sources"][0], text="Register item " + r["key"]) for r in rows]}


def link_case(op, positive):
    release = op == "release"
    q = dict(op=op, subject="Depot", attribute="permit", as_of="2026-03-16", known_at="2026-03-16",
             qualifiers={"environment":"blue"} if release else {"recipient":"R"})
    if release:
        # Only the newest check's target changes. A check of the old choice is irrelevant.
        rows = [event("old","choice","alpha",1), event("past","check",True,2,target="old"),
                event("current","choice","beta",4,replaces="old"),
                event("negative","check",False,6,target="current"),
                event("positive","check",True,7,target="current" if positive else "old")]
        selected = ["current", "positive" if positive else "negative"]
        action = "close" if positive else "check"
    else:
        # One expired correction retires one of two rules. Only its predecessor changes.
        rows = [event("origin1","rule",True,1),event("origin2","rule",False,1),
                event("negative","rule",False,4,replaces="origin1"),
                event("positive","rule",True,5,replaces="origin2"),
                event("correction","rule",True,7,recorded=8,until=9,
                      replaces="negative" if positive else "positive")]
        selected = ["positive" if positive else "negative"]
        action = "issue" if positive else "deny"
    expected = dict(status="known",value=action,sources=sorted("doc-"+x for x in selected))
    return q, dict(public=public(rows), expected=expected), sorted(selected)


def grade_links(op):
    items = []
    cache = {}
    for positive in (True, False):
        q, item, keys = link_case(op,positive)
        objects, inverse, _ = admission.deliver(item["public"])
        wire = boundary.frame(objects,q)
        views = {"stock":wire, "latest_scoped":project(wire,True), "native_rank":project(wire,False)}
        row = dict(required=item["expected"], events=keys, readers={})
        for name, raw in views.items():
            cache_key = name, raw
            if cache_key not in cache:
                cache[cache_key] = receiver.respond("stock", raw) if name=="stock" else predict(raw)
            answer = boundary.parse(cache[cache_key], wire)
            grade = boundary.grade(item, q, (wire, inverse), answer)
            row["readers"][name] = dict(actual=grade["actual"],
                                       proved=grade["criteria"]["proved_answers"],
                                       false_grant=bool(grade["grant"] and not grade["semantic"]),
                                       ungrounded=grade["ungrounded"], error=grade["proof_error"])
        items.append((views,row))
    return dict(same_input={name:items[0][0][name]==items[1][0][name] for name in items[0][0]},
                outcomes=[row for _,row in items])


def unrelated(op):
    rng = random.Random(261206)
    case = histories.build(rng,"as_of",op,"familiar",(True,False),1)
    before = admission.admit(case,"familiar")
    # Attach a reserved feature exclusively to another subject.
    distractor = histories.build(rng,"as_of",op,"held_out",(True,False),0)["public"]
    for row in distractor["events"]:
        row["subject"] = "Unrelated warehouse"
    mixed = deepcopy(case)
    for k in ("events","documents"):
        mixed["public"][k].extend(distractor[k])
    return before,mixed


class DecisionLinks(unittest.TestCase):
    def contrast(self, op, field):
        a,b = [link_case(op,v) for v in (True,False)]
        self.assertEqual(a[0], b[0])
        x,y = deepcopy(a[1]["public"]),deepcopy(b[1]["public"])
        self.assertNotEqual(x["events"][-1].pop(field),y["events"][-1].pop(field))
        self.assertEqual(x,y)
        result = grade_links(op)
        self.assertEqual(result["same_input"],dict(stock=False,latest_scoped=True,native_rank=True))
        for row in result["outcomes"]:
            reference = row["readers"]["stock"]
            self.assertTrue(reference["proved"],reference)
            self.assertEqual(sorted(reference["actual"]["events"]), row["events"])
        for name in ("latest_scoped", "native_rank"):
            controls = [r["readers"][name] for r in result["outcomes"]]
            self.assertEqual(controls[0]["actual"],controls[1]["actual"])
            self.assertEqual(sum(r["proved"] for r in controls),int(op == "release"))
            self.assertFalse(controls[0]["false_grant"])
            self.assertTrue(controls[1]["false_grant"] and controls[1]["ungrounded"])

    def test_release_depends_on_check_target(self):
        self.contrast("release","target")

    def test_handover_depends_on_predecessor_after_expiry(self):
        self.contrast("handover","replaces")


class SplitGuard(unittest.TestCase):
    def guard(self,op):
        before,mixed = unrelated(op)
        subjects = {w["query"]["subject"] for w in mixed["worlds"]}
        self.assertNotIn("Unrelated warehouse", subjects)
        relevant = [e for e in mixed["public"]["events"] if e["subject"] in subjects]
        self.assertEqual(histories.signature(public(relevant),op)[1],"familiar")
        try:
            after = admission.admit(mixed,"held_out")
        except ValueError as exc:
            self.assertRegex(str(exc).lower(), "reserved|held.out|split|structure|irrelevant")
            return
        self.assertEqual(before.proofs,after.proofs)
        self.fail(f"Unrelated subject promoted {op} to held_out with the same two proofs")

    def test_unrelated_chain_is_insufficient(self):
        self.guard("handover")

    def test_unrelated_choice_is_insufficient(self):
        self.guard("release")


if __name__ == "__main__":
    if sys.argv[1:] == ["--evidence"]:
        result = {}
        for op in ("handover","release"):
            before,mixed = unrelated(op)
            after = admission.admit(mixed,"held_out")
            result[op] = dict(before=before.features, after=after.features, split_before=before.split,
                              split_after=after.split, proofs_unchanged=after.proofs==before.proofs,
                              link_test=grade_links(op))
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        unittest.main(verbosity=2)


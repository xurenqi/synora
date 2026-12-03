import unittest
from copy import deepcopy
from evals.claim_scope_pilot import plan
from synora.claim_proposal_v5 import decode,preview
from synora.claim_proposal_v4 import decode as decode_v4
from synora.claim_view import select_records
from synora.store import Conflict,encode

class V5Tests(unittest.TestCase):
    def setUp(self):
        self.case=plan()["cases"][0]
        self.at=self.case["at"]
        self.before=deepcopy(self.case["claims"])
        self.claim={k:deepcopy(self.before[0][k]) for k in ("key","topic","text","epistemic","conditions","from","until")}
        self.claim.update(text="先概述，再按需展开。",**{"from":self.at})
    def payload(self,ops=None,labels=None):
        return encode({"edits":ops if ops is not None else [],"nonpersistent":labels if labels is not None else []})
    def replace(self,**changes):
        return {"op":"replace","record":"s1","claim":{**self.claim,**changes}}
    def read(self,raw):return preview(raw,self.case,7)
    def test_replacement_exact_atomic_effect(self):
        status,after,p=self.read(self.payload([self.replace()],["redundant","current_turn"]))
        self.assertEqual(status,"preview")
        self.assertEqual(p["proposal"]["edits"][0],{"op":"close","record":"s1","at":self.at})
        self.assertEqual(after[0]["until"],self.at)
        self.assertEqual(after[1],self.before[1])
        self.assertEqual(after[2]["text"],self.claim["text"])
        self.assertEqual(after[2]["observation_event"],7)
        self.assertEqual(self.case["claims"],self.before)
        old=select_records(after,topics=["tutorials"],at=self.before[0]["from"])["claims"]
        now=select_records(after,topics=["tutorials"],at=self.at)["claims"]
        self.assertEqual(next(r["record"] for r in old if r["key"]=="detail"),"s1")
        self.assertEqual(next(r["text"] for r in now if r["key"]=="detail"),self.claim["text"])
    def test_replace_cannot_change_scope_or_expiry(self):
        for changes in ({"key":"other"},{"topic":"other"},{"conditions":{"kind":"demo"}},
                        {"until":"2026-12-01T00:00:00+08:00"}):
            with self.subTest(changes=changes),self.assertRaises(Conflict):
                self.read(self.payload([self.replace(**changes)]))
        self.assertEqual(self.case["claims"],self.before)
    def test_unknown_record_and_duplicate_target_rejected(self):
        r=self.replace();r["record"]="unknown"
        with self.assertRaises(Conflict):self.read(self.payload([r]))
        with self.assertRaises(Conflict):
            self.read(self.payload([self.replace(),{"op":"close","record":"s1","at":self.at}]))
        self.assertEqual(self.case["claims"],self.before)
    def test_no_change_and_independent_labels(self):
        for labels in ([],["current_turn"],["redundant","excluded","uncertain"]):
            status,after,p=self.read(self.payload(labels=labels))
            self.assertEqual(status,"no_change")
            self.assertEqual(after,self.before)
            self.assertEqual(p["nonpersistent"],labels)
            self.assertEqual(p["proposal"],{"no_change":True})
    def test_nonpersistent_cannot_contain_edits_or_text(self):
        for labels in (["durable"],["current_turn","current_turn"],[{"scope":"excluded","text":"secret"}],
                       [{"scope":"current_turn","edits":[self.replace()]}], "current_turn"):
            with self.subTest(labels=labels),self.assertRaises(ValueError):
                self.read(self.payload(labels=labels))
    def test_invalid_conditions_stay_invalid(self):
        for cond in ([],{"load":80},{"load":"80_percent"},{"load":True}):
            claim={**self.claim,"key":"report","conditions":cond}
            with self.assertRaises(ValueError):
                self.read(self.payload([{"op":"add","claim":claim}]))
    def test_old_contracts_not_silently_accepted(self):
        for raw in ('{"no_change":true}','{"decisions":[{"scope":"durable","edits":[]}]}',
                    '{"edits":[],"nonpersistent":[],"approved":true}',
                    '{"edits":[],"edits":[],"nonpersistent":[]}'):
            with self.assertRaises(ValueError):self.read(raw)
        with self.assertRaises(ValueError):decode_v4(
            '{"decisions":[{"scope":"durable","edits":[]}]}',observed_at=self.at,records=self.before)
    def test_expanded_budget_and_unordered_add_close(self):
        with self.assertRaises(ValueError):
            decode(self.payload([self.replace() for _ in range(5)]),observed_at=self.at,records=self.before)
        with self.assertRaises(Conflict):
            self.read(self.payload([{"op":"add","claim":self.claim},{"op":"close","record":"s1","at":self.at}]))
    def test_late_invalid_edit_has_no_partial_effect(self):
        bad={"op":"close","record":"s2","at":"2020-01-01T00:00:00+08:00"}
        with self.assertRaises(Conflict):self.read(self.payload([self.replace(),bad]))
        self.assertEqual(self.case["claims"],self.before)
    def test_existing_valid_default_and_nested_scope_retained(self):
        case=plan()["cases"][2]
        old=deepcopy(case["claims"])
        new={**{k:old[1][k] for k in ("key","topic","epistemic","until")},
             "text":"出口装配图用毫米。","conditions":{"project":"export","drawing":"assembly"},"from":case["at"]}
        status,after,_=preview(self.payload([{"op":"add","claim":new}],["current_turn","redundant"]),case,8)
        self.assertEqual(status,"preview")
        self.assertEqual(after[:2],old)
        for context,expected in (({},"s1"),({"project":"export"},"s2"),({"project":"export","drawing":"assembly"},"p.1")):
            r=select_records(after,topics=["drawings"],at=case["at"],context=context)
            self.assertEqual(r["claims"][0]["record"],expected)

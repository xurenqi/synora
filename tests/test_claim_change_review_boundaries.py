"""Developer-authored boundary cases; not a blind semantic benchmark.

Characterize the existing detached review checker without changing it.
Expected signals are deliberately distinct from semantic truth.
"""
import unittest
from copy import deepcopy
from evals.claim_prompt_holdout import seed,AT
from synora.claim_change_review import inspect
from synora.scope_vocabulary import ScopeVocabulary,UnknownScope
from synora.claim_proposal import _digest

LATER="2026-11-22T10:00:00+08:00"
SPEC={"prints":{"size":{"aliases":["paper_size"],"values":{"a4":["standard"],"a3":[]}},
                "purpose":{"aliases":[],"values":{"archive":[],"draft":[]}}}}
OLD=seed("s1","paper","prints","打印默认使用A4。")
def claim(text,conditions=None,at=AT):
    return {"key":"paper","topic":"prints","text":text,"epistemic":"stated",
            "conditions":conditions or {},"from":at,"until":None}
def add(text,conditions=None,at=AT):
    return {"op":"add","claim":claim(text,conditions,at)}
def close(at=AT):
    return {"op":"close","record":"s1","at":at}

class ReviewBoundaryTests(unittest.TestCase):
    def review(self,message,edits,records=None,spec=None):
        c={"at":AT,"message":message,"claims":deepcopy([OLD] if records is None else records)}
        p={"edits":edits,"nonpersistent":[]}
        base=_digest([c,p])
        result=inspect(c,p,vocabulary=ScopeVocabulary(SPEC if spec is None else spec))
        self.assertEqual(base,_digest([c,p]))
        self.assertFalse(result["applied"])
        self.assertEqual(result["semantic_quality"],"not_evaluated")
        return result

    def test_legitimate_retirement_is_not_automatically_rejected(self):
        r=self.review("取消所有打印纸张默认规定，仅档案使用A4。",[close(),add("档案使用A4。",{"purpose":"archive"})])
        self.assertIn("wider_scope_closed_with_narrower_addition",[x["code"] for x in r["signals"]])

    def test_legitimate_same_scope_correction(self):
        r=self.review("默认改用A3。",[{"op":"replace","record":"s1","claim":claim("打印默认使用A3。")}])
        self.assertEqual(r["status"],"no_structural_signal")

    def test_missed_delayed_narrowing(self):
        r=self.review("默认继续使用A4，两天后档案使用A3。",[close(),add("档案使用A3。",{"purpose":"archive"},LATER)])
        # Known limitation: checker v1 only compares the same boundary.
        self.assertEqual(r["status"],"no_structural_signal")

    def test_missed_unjustified_close(self):
        r=self.review("今天不用打印。",[close()])
        # Known limitation: pure structural analysis cannot decide justification.
        self.assertEqual(r["status"],"no_structural_signal")

    def test_contradictory_alias_conditions(self):
        r=self.review("档案规则待确认。",[add("使用A3。",{"size":"a4","paper_size":"a3"})])
        self.assertEqual([x["code"] for x in r["signals"]],["unmapped_new_scope"])

    def test_alias_duplicate_dimensions_and_values(self):
        v=ScopeVocabulary(SPEC)
        self.assertEqual(v.normalize("prints",{"size":"a4","paper_size":"standard"}),{"size":"a4"})
        with self.assertRaises(UnknownScope):v.normalize("prints",{"size":"a4","paper_size":"a3"})

    def test_unknown_query_and_claim_do_not_widen(self):
        v=ScopeVocabulary(SPEC)
        base=[OLD,seed("s2","paper","prints","特殊打印用A3。",{"purpose":"new"})]
        r=v.select(base,topics=["prints"],at=AT,contexts={"prints":{"purpose":"archive"}})
        self.assertEqual(r["claims"],[])
        self.assertEqual(r["blocked"][0]["reason"],"unmapped_claim_scope")
        r=v.select([OLD],topics=["prints"],at=AT,contexts={"prints":{"purpose":"new"}})
        self.assertEqual(r["claims"],[])
        self.assertEqual(r["blocked"][0]["reason"],"unknown_context")

    def test_ambiguous_alias_is_rejected(self):
        spec=deepcopy(SPEC)
        spec["prints"]["purpose"]["aliases"]=["paper_size"]
        with self.assertRaises(ValueError):ScopeVocabulary(spec)
        spec=deepcopy(SPEC)
        spec["prints"]["size"]["values"]["a3"]=["standard"]
        with self.assertRaises(ValueError):ScopeVocabulary(spec)

    def test_alias_equivalent_active_records_conflict(self):
        records=[seed("s1","paper","prints","A4。",{"size":"a4"}),
                 seed("s2","paper","prints","A3。",{"paper_size":"standard"})]
        r=ScopeVocabulary(SPEC).select(records,topics=["prints"],at=AT,contexts={"prints":{"size":"a4"}})
        self.assertEqual(r["claims"],[])
        self.assertEqual(len(r["conflicts"]),1)

if __name__=="__main__":unittest.main()

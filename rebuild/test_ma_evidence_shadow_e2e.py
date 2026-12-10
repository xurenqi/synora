"""Isolated real BGE / MA proposal smoke tests for the opt-in shadow hook."""
import os
import time
import unittest
from unittest.mock import patch
from rebuild import ma_unified

@unittest.skipUnless(os.getenv("SYNORA_MA_MODEL_CACHE"),"requires existing local BGE")
class EvidenceShadowTests(unittest.TestCase):
    def setUp(self):
        self.now=time.time()
        texts=["我买露营灯花了128元。","知道了。","露营灯昨天到货了。","好的。","我周末去河边散步。","收到。"]
        self.rows=[]
        for i,t in enumerate(texts):
            role="user" if i%2==0 else "ai"
            turn=str(i//2)
            self.rows.append(dict(id=turn+":"+role,text=t,parent=turn+":user" if role=="ai" else "",day=(self.now-(len(texts)-i)*60)/86400))
    def proposal(self,q,mode):
        with patch.dict(os.environ,{"SYNORA_MA_EVIDENCE_MODE":mode}):
            return ma_unified.propose((self.rows,set(),{},{}),"fixture","request",q,{"route":"A"},self.now,[])
    def assert_unchanged(self,legacy,shadow):
        for k in ("owner","request","route","reason","candidates"):
            self.assertEqual(legacy[k],shadow[k],k)
        for k in ("sufficient","gate_accepted","review_required","conflict","semantic_context_eligible"):
            self.assertEqual(legacy["diagnostics"].get(k),shadow["diagnostics"].get(k),k)
    def test_shadow_price_and_missing_payment(self):
        for q in ("你记得我的露营灯花了多少钱吗？","我的露营灯用什么方式付款？"):
            legacy=self.proposal(q,"legacy");shadow=self.proposal(q,"shadow")
            self.assertNotIn("evidence_policy_shadow",legacy["diagnostics"])
            self.assert_unchanged(legacy,shadow)
            report=shadow["diagnostics"]["evidence_policy_shadow"]
            self.assertEqual(report["policy"],"slot-support-shadow-v1")
            self.assertFalse(report["query_plan_verified"])
            print("shadow",report)
            if "多少钱" in q:self.assertEqual(report["after"],1)
            else:self.assertEqual(report["after"],0)
    def test_local_failure_does_not_change_original(self):
        q="露营灯花了多少钱？"
        legacy=self.proposal(q,"legacy")
        with patch("rebuild.ma_runtime.evidence_policy.evaluate",side_effect=RuntimeError("fixture failure")):
            shadow=self.proposal(q,"shadow")
        self.assert_unchanged(legacy,shadow)
        self.assertEqual(shadow["diagnostics"]["evidence_policy_shadow"],{"state":"unavailable"})
if __name__=="__main__":unittest.main()

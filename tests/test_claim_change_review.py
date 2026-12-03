import unittest
from copy import deepcopy
from evals.claim_scope_challenge import cases
from evals.claim_prompt_holdout import seed,AT
from synora.claim_change_review import inspect
from synora.scope_vocabulary import ScopeVocabulary
from synora.claim_proposal import _digest

class ChangeReviewTests(unittest.TestCase):
    def setUp(self):
        self.cases={c["id"]:c for c in cases()}

    def review(self,c,p,vocabulary=None):
        b=_digest(c);q=_digest(p)
        r=inspect(c,p,vocabulary=ScopeVocabulary(vocabulary if vocabulary is not None else c["reference"]["vocabulary"]))
        self.assertEqual(_digest(c),b)
        self.assertEqual(_digest(p),q)
        self.assertFalse(r["applied"])
        self.assertEqual(r["semantic_quality"],"not_evaluated")
        self.assertEqual(r["proposal_sha256"],q)
        return r

    def test_oracles(self):
        for c in self.cases.values():
            with self.subTest(case=c["id"]):
                self.assertEqual(self.review(c,c["reference"]["oracle"])["status"],"no_structural_signal")

    def test_broader_closure_and_unknown_value(self):
        c=self.cases["S01"]
        p=deepcopy(c["reference"]["oracle"])
        p["edits"].insert(0,{"op":"close","record":"s2","at":AT})
        extra=deepcopy(p["edits"][1]);extra["claim"]["conditions"]["purpose"]="non-navigation"
        extra["claim"]["text"]="手机非导航地图使用竖版。";p["edits"].append(extra)
        r=self.review(c,p)
        codes=[x["code"] for x in r["signals"]]
        self.assertIn("unmapped_new_scope",codes)
        self.assertIn("wider_scope_closed_with_narrower_addition",codes)

    def test_exact_redundant_replacement(self):
        c=self.cases["S01"];old=c["claims"][0]
        claim={k:deepcopy(old[k]) for k in ("key","topic","text","epistemic","conditions","from","until")}
        claim["from"]=AT
        p={"edits":[{"op":"replace","record":"s1","claim":claim}],"nonpersistent":[]}
        self.assertEqual([x["code"] for x in self.review(c,p)["signals"]],["unchanged_rule_replaced"])

    def test_reviewed_synonym_not_unknown(self):
        c=self.cases["S05"];p=deepcopy(c["reference"]["oracle"])
        p["edits"][0]["claim"]["conditions"]={"ticket_type":"vip"}
        self.assertEqual(self.review(c,p)["status"],"review_required")
        spec=deepcopy(c["reference"]["vocabulary"])
        spec["tickets"]["tier"]["aliases"]=["ticket_type"]
        self.assertEqual(self.review(c,p,spec)["status"],"no_structural_signal")

    def test_no_semantic_approval_even_without_signal(self):
        c=self.cases["S04"];p={"edits":[],"nonpersistent":[]}
        r=self.review(c,p)
        self.assertEqual(r["status"],"no_structural_signal")
        self.assertEqual(r["semantic_quality"],"not_evaluated")

if __name__=="__main__":unittest.main()

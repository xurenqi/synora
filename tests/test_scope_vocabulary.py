import copy
import unittest
from synora.scope_vocabulary import ScopeVocabulary,UnknownScope
from evals.claim_prompt_holdout import seed,AT

SPEC={"documentation":{"audience":{"aliases":[],"values":{"us_customer":["us"],"other_customer":["other"]}},
       "document_type":{"aliases":["doc_type"],"values":{"repair_manual":["maintenance_manual"],"other_document":["other"]}}}}
def records():
    return [seed("s1","units","documentation","公制"),
            seed("s2","units","documentation","英制",{"audience":"us_customer"}),
            seed("s3","units","documentation","维修手册使用公制",{"audience":"us","doc_type":"maintenance_manual"})]

class ScopeVocabularyTests(unittest.TestCase):
    def setUp(self):self.v=ScopeVocabulary(SPEC);self.rows=records()
    def choose(self,ctx):
        return self.v.select(self.rows,topics=["documentation"],at=AT,contexts={"documentation":ctx})
    def test_explicit_aliases_and_no_source_mutation(self):
        before=copy.deepcopy(self.rows)
        a=self.choose({"audience":"us","doc_type":"maintenance_manual"})
        b=self.choose({"audience":"us_customer","document_type":"repair_manual"})
        self.assertEqual(a,b);self.assertEqual(a["claims"][0]["record"],"s3")
        self.assertEqual(a["scope_status"],"resolved");self.assertEqual(self.rows,before)
        a["claims"][0]["text"]="changed"
        self.assertEqual(self.rows,before)
    def test_known_nonmatching_context_preserves_default(self):
        self.assertEqual(self.choose({"audience":"other","document_type":"repair_manual"})["claims"][0]["record"],"s1")
        self.assertEqual(self.choose({"audience":"us_customer","document_type":"other"})["claims"][0]["record"],"s2")
    def test_missing_or_unknown_context_does_not_silently_fall_back(self):
        for ctx in ({},{"audience":"us"},{"document_type":"repair_manual"}):
            result=self.choose(ctx);self.assertEqual(result["claims"],[])
            self.assertEqual(result["blocked"][0]["reason"],"incomplete_context")
        self.assertEqual(self.choose({"audience":"unknown"})["blocked"][0]["reason"],"unknown_context")
        self.assertEqual(self.choose({"unexpected":"us"})["claims"],[])
        # Known other audience rules out every US-only override even when
        # the document type is absent.
        self.assertEqual(self.choose({"audience":"other"})["claims"][0]["record"],"s1")
    def test_unknown_claim_only_blocks_its_key(self):
        self.rows.append(seed("s4","units","documentation","未知限定",{"audience":"new_region"}))
        self.rows.append(seed("s5","font","documentation","使用清晰字体"))
        r=self.choose({"audience":"other","document_type":"other"})
        self.assertEqual([x["key"] for x in r["claims"]],["font"])
        self.assertEqual(r["blocked"],[{"topic":"documentation","key":"units","reason":"unmapped_claim_scope"}])
    def test_alias_conflict_is_not_arbitrary_winner(self):
        self.rows.append(seed("s4","units","documentation","另一规则",
            {"audience":"us_customer","document_type":"repair_manual"}))
        r=self.choose({"audience":"us","doc_type":"maintenance_manual"})
        self.assertEqual(r["claims"],[]);self.assertEqual(r["conflicts"][0]["records"],["s3","s4"])
        self.assertEqual(r["scope_status"],"incomplete")
        with self.assertRaises(UnknownScope):
            self.v.normalize("documentation",{"doc_type":"other","document_type":"repair_manual"})
    def test_vocabulary_validation_and_defensive_copy(self):
        spec=copy.deepcopy(SPEC);spec["documentation"]["audience"]["values"]["other_customer"].append("us")
        with self.assertRaises(ValueError):ScopeVocabulary(spec)
        d=self.v.describe();d["documentation"]["audience"]["values"].clear()
        self.assertEqual(self.v.normalize("documentation",{"audience":"us"}),{"audience":"us_customer"})
        with self.assertRaises(ValueError):
            self.v.select(self.rows,topics=["documentation"],at=AT,contexts={})

"""Offline adversarial second-opinion contract tests, not model accuracy."""
import json
import unittest
from copy import deepcopy
from evals.vocabulary_discovery_wire_pairs import cases, response
from synora.vocabulary_discovery import _extend
from synora.vocabulary_semantic_review import NAME,prepare,decode
from synora.store import Conflict,encode
import test_vocabulary_multi_pair_boundaries as multi

def candidate(data,items):
    spec,uncertain=_extend(data,items)
    return {"status":"uncertain" if uncertain else "candidate",
        "items":items,"uncertain":uncertain,"spec":spec}

def affected(data,conditions):
    data["claims"]=[{"key":"manual-format","topic":"manuals","text":"指定手册使用简版。",
        "epistemic":"stated","conditions":conditions,
        "from":"2026-12-03T13:00:00+08:00","until":None}]
    return data

class SemanticReviewTests(unittest.TestCase):
    def setUp(self):
        c=cases()[0]
        self.data=c["data"];self.candidate=candidate(self.data,[c["reference"]])
    def raw(self,rows):
        r=response(NAME,[])
        r["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"]=encode({"judgements":rows})
        return r
    def rows(self,d,c,verdict="agree"):
        p=prepare(d,c)
        body=json.loads(p["request"]["messages"][1]["content"])
        return [{"target":x["id"],"verdict":verdict,"rationale":"合成参考判定",
                 **({"quote":d["observation"]} if verdict!="uncertain" else {})}
                for x in body["targets"]]
    def evaluate(self,d,c,rows,raw=None):
        p=prepare(d,c)
        return decode(self.raw(rows) if raw is None else raw,d,c,
            expected_request_sha256=p["request_sha256"],expected_candidate_sha256=p["candidate_sha256"])
    def test_exact_input_full_conditions_and_no_proposer_rationale(self):
        p=prepare(self.data,self.candidate)
        body=json.loads(p["request"]["messages"][1]["content"])
        self.assertEqual(body["observation"],self.data["observation"])
        self.assertEqual(body["vocabulary"],self.data["vocabulary"])
        self.assertEqual(body["targets"][1]["claim"],self.data["claims"][0])
        self.assertEqual(body["targets"][1]["normalized_scope"],{"audience":"operator"})
        self.assertNotIn("rationale",body["targets"][0]["mapping"])
        self.assertEqual(set(body),{"observation","vocabulary","targets"})
        self.assertTrue(p["request"]["tools"][0]["function"]["strict"])
        self.assertEqual(p["request"]["max_tokens"],512)
        self.assertEqual(p["structural_blocks"],[])
    def test_all_five_frozen_reference_mappings_and_abstention(self):
        for c in cases():
            d=c["data"];a=candidate(d,[c["reference"]])
            verdict="uncertain" if a["status"]=="uncertain" else "agree"
            r=self.evaluate(d,a,self.rows(d,a,verdict))
            self.assertEqual(r["status"],"reviewed")
            # Unmapped claim remains a deterministic block.
            expected="reject" if prepare(d,a)["structural_blocks"] else verdict
            self.assertEqual(r["outcome"],expected)
            self.assertFalse(r["applied"]);self.assertEqual(r["authority"],"none")
    def test_wrong_but_structurally_valid_alias_second_opinion(self):
        d=affected(multi.data([("reader","audit")]),{"reader":"audit"})
        a=candidate(d,[multi.item("reader","audit","dimension_alias","purpose","audit")])
        self.assertEqual(prepare(d,a)["structural_blocks"],[])
        rows=self.rows(d,a)
        rows[0]["verdict"]="reject"
        rows[0]["rationale"]="阅读对象明确是受众，并非用途。"
        self.assertEqual(self.evaluate(d,a,rows)["outcome"],"reject")
        # If the reviewer is also wrong, agreement is still merely advice.
        r=self.evaluate(d,a,self.rows(d,a))
        self.assertEqual(r["outcome"],"agree")
        self.assertEqual(r["authority"],"none")
        self.assertFalse(r["applied"])
    def test_contradictory_full_scope_overrides_unanimous_agreement(self):
        d=affected(multi.data([("reader","operator")]),{"reader":"operator","audience":"supervisor"})
        a=candidate(d,[multi.item("reader","operator","dimension_alias","audience","operator")])
        p=prepare(d,a)
        self.assertEqual(p["structural_blocks"],[{"id":"c1","code":"unresolved_or_contradictory_scope"}])
        r=self.evaluate(d,a,self.rows(d,a))
        self.assertEqual(r["outcome"],"reject")
    def test_incidentally_resolved_uncertainty_cannot_be_promoted(self):
        d=affected(multi.data([("reader","operator"),("reader","supervisor")]),{"reader":"operator"})
        d["claims"].append({**d["claims"][0],"key":"other","conditions":{"reader":"supervisor"}})
        a=candidate(d,[multi.item("reader","operator","dimension_alias","audience","operator"),
            multi.item("reader","supervisor","uncertain")])
        p=prepare(d,a)
        self.assertEqual(p["structural_blocks"],[])
        self.assertTrue(p["candidate_uncertain"])
        self.assertEqual(self.evaluate(d,a,self.rows(d,a))["outcome"],"uncertain")
    def test_review_uncertainty_blocks_agreement(self):
        rows=self.rows(self.data,self.candidate)
        rows[1]={"target":"c1","verdict":"uncertain","rationale":"证据不足"}
        self.assertEqual(self.evaluate(self.data,self.candidate,rows)["outcome"],"uncertain")
    def test_bad_target_duplicate_missing_quote_and_authority(self):
        good=self.rows(self.data,self.candidate)
        for change in (
            lambda x:x[0].update(target="m999"),
            lambda x:x[1].update(target="m1"),
            lambda x:x.pop(),
            lambda x:x[0].update(quote="not in observation"),
            lambda x:x[0].update(approved=True),
            lambda x:x[0].update(rationale=""),
            lambda x:x[0].update(verdict="uncertain"),
        ):
            rows=deepcopy(good);change(rows)
            r=self.evaluate(self.data,self.candidate,rows)
            self.assertEqual((r["status"],r["outcome"],r["judgements"]),("invalid","uncertain",[]))
            self.assertFalse(r["applied"])
    def test_invalid_envelope_does_not_retain_raw(self):
        raw=self.raw(self.rows(self.data,self.candidate))
        raw["choices"][0]["message"]["content"]="SYNTHETIC_PRIVATE_MARKER"
        r=self.evaluate(self.data,self.candidate,[],raw=raw)
        self.assertEqual(r["status"],"invalid")
        self.assertNotIn("SYNTHETIC_PRIVATE_MARKER",encode(r))
    def test_exact_candidate_and_request_hash_pins(self):
        p=prepare(self.data,self.candidate)
        changed=deepcopy(self.candidate);changed["items"][0]["rationale"]="不同理由"
        self.assertEqual(prepare(self.data,changed)["request_sha256"],p["request_sha256"])
        with self.assertRaises(Conflict):
            decode(self.raw(self.rows(self.data,changed)),self.data,changed,
                expected_request_sha256=p["request_sha256"],expected_candidate_sha256=p["candidate_sha256"])
        changed_data=deepcopy(self.data);changed_data["claims"][0]["text"]="改变认知文本"
        with self.assertRaises(Conflict):
            decode(self.raw(self.rows(changed_data,self.candidate)),changed_data,self.candidate,
                expected_request_sha256=p["request_sha256"],expected_candidate_sha256=p["candidate_sha256"])
    def test_missing_claim_coverage_and_candidate_spec_tamper(self):
        d=deepcopy(self.data);d["claims"]=[]
        with self.assertRaises(ValueError):prepare(d,self.candidate)
        a=deepcopy(self.candidate);a["spec"]=deepcopy(self.data["vocabulary"])
        with self.assertRaises(Conflict):prepare(self.data,a)
        d=deepcopy(self.data);d["claims"][0]["conditions"]={"medium":"web"}
        with self.assertRaises(ValueError):prepare(d,self.candidate)

if __name__=="__main__":unittest.main()

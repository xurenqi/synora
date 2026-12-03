"""Compact wire candidate tests; no external transport."""
import json
import unittest
from copy import deepcopy
from evals.vocabulary_discovery_holdout import cases,oracle,plan
from evals.vocabulary_discovery_diagnostic_holdout import cases as diagnostic_cases
from synora.vocabulary_discovery import _payload as v1_payload,_decode_diagnostic as v1_decode,NAME as V1_NAME,VocabularyDiscovery,SLOT
from synora.vocabulary_discovery_compact import _payload,_decode_diagnostic,_catalog,NAME
from synora.store import Conflict,encode
import test_vocabulary_discovery as fixture

def reply(items,name=NAME):
    return {"choices":[{"finish_reason":"tool_calls","message":{"content":None,
        "tool_calls":[{"type":"function","id":"fixture","function":{"name":name,
        "arguments":encode({"items":items})}}]}}]}

def to_compact(data,items):
    pairs,targets=_catalog(data)
    out=[]
    for x in items:
        pid=next(k for k,p in pairs.items() if all(p[f]==x[f] for f in ("topic","dimension","value")))
        kind=x["kind"]
        y={"pair":pid,"kind":kind,"rationale":x["rationale"]}
        if kind!="uncertain":y["quote"]=x["quote"]
        if kind in ("dimension_alias","value_alias"):
            y["kind"]="alias"
            y["target"]=next(k for k,v in targets.items() if v==(pid,kind,x["canonical_dimension"],x["canonical_value"]))
        out.append(y)
    return out

class CompactContractTests(unittest.TestCase):
    def test_all_ten_reference_dispositions_equal(self):
        # Offline reference envelopes, not replays of paid requests.
        for c in cases()+diagnostic_cases():
            data=c["data"];raw=oracle(c)
            v1,code=v1_decode(raw,data)
            self.assertIsNone(code,c["id"])
            items=to_compact(data,v1["items"])
            v2,code=_decode_diagnostic(reply(items),data)
            self.assertIsNone(code,c["id"])
            self.assertEqual(v1,v2,c["id"])
            self.assertEqual(len(items[0]),3 if items[0]["kind"]=="uncertain" else 5 if items[0]["kind"]=="alias" else 4)
    def test_frozen_v1_request_unchanged(self):
        from synora.claim_proposal import _digest
        from evals.vocabulary_discovery_diagnostic_holdout import plan as dplan
        self.assertEqual(_digest(plan()),"888cd2e80c4fa7ecdbcdf7825b651c8c84083d8df4d9b3b46945e9c32c3ff37b")
        self.assertEqual(_digest(dplan()),"bc576f41b7b82d66101a25915509b0d895acdde547d6d42c08f826b689e8c4dd")
    def test_strict_variants_and_input_scope(self):
        data=cases()[0]["data"];p=_payload(data)
        self.assertEqual(p["max_tokens"],512)
        self.assertEqual(p["temperature"],0.1)
        self.assertIs(p["thinking"],False)
        fn=p["tools"][0]["function"]
        self.assertIs(fn["strict"],True)
        variants=fn["parameters"]["properties"]["items"]["items"]["anyOf"]
        self.assertEqual(len(variants),3)
        for v in variants:
            self.assertIs(v["additionalProperties"],False)
            self.assertEqual(set(v["required"]),set(v["properties"]))
        d=json.loads(p["messages"][1]["content"])
        self.assertEqual(d["observation"],data["observation"])
        self.assertEqual(d["claims"],data["claims"])
        self.assertEqual(d["vocabulary"],data["vocabulary"])
        self.assertEqual({k:d["unknown"][0][k] for k in ("topic","dimension","value")},data["unknown"][0])
    def test_reject_bad_handles_fields_evidence(self):
        c=cases()[0];data=c["data"];v1,_=v1_decode(oracle(c),data);good=to_compact(data,v1["items"])[0]
        for item,code in [
            ({**good,"pair":"p999"},"pair_mismatch"),
            ({**good,"target":"p999a1"},"canonical_relation"),
            ({**good,"approved":True},"item_fields"),
            ({**good,"quote":"not present"},"quote_mismatch"),
            ({"pair":"p1","kind":"uncertain","rationale":"不足","quote":""},"item_fields"),
            ({"pair":"p1","kind":"new_value","rationale":"新增","quote":good["quote"]},"canonical_relation"),
        ]:
            result,actual=_decode_diagnostic(reply([item]),data)
            self.assertEqual(actual,code);self.assertEqual(result["status"],"invalid")
            self.assertEqual(result["items"],[])
        self.assertEqual(_decode_diagnostic(reply([good,good]),data)[1],"pair_duplicate")
        self.assertEqual(_decode_diagnostic(reply([good],V1_NAME),data)[1],"envelope_function")
    def test_cross_pair_target_and_partial_uncertainty(self):
        c=cases()[0];d=deepcopy(c["data"]);v1,_=v1_decode(oracle(c),d)
        d["unknown"].append({"topic":"catalog","dimension":"audience","value":"contractor"})
        d["observation"]+="承包商类别目前没有定义。"
        good=to_compact(d,v1["items"])[0]
        self.assertEqual(_decode_diagnostic(reply([good]),d)[1],"pair_missing")
        second={"pair":"p2","kind":"alias","target":good["target"],"quote":good["quote"],"rationale":"测试"}
        self.assertEqual(_decode_diagnostic(reply([good,second]),d)[1],"canonical_relation")
        second={"pair":"p2","kind":"uncertain","rationale":"类别未定义"}
        r,code=_decode_diagnostic(reply([good,second]),d)
        self.assertIsNone(code);self.assertEqual(r["status"],"uncertain")
        self.assertEqual(r["uncertain"],[["catalog","audience","contractor"]])
    def test_mixed_output_and_invalid_json(self):
        d=cases()[0]["data"];r=reply([])
        r["choices"][0]["message"]["content"]="额外内容"
        self.assertEqual(_decode_diagnostic(r,d)[1],"envelope_mixed_output")
        r=reply([]);r["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"]='{"items":[],"items":[]}'
        self.assertEqual(_decode_diagnostic(r,d)[1],"arguments_json")

class CompactIntegrationTests(unittest.TestCase):
    open=fixture.DiscoveryTests.open
    admit=fixture.DiscoveryTests.admit
    infer=fixture.DiscoveryTests.infer
    unknown=fixture.DiscoveryTests.unknown
    preview=fixture.DiscoveryTests.preview
    apply=fixture.DiscoveryTests.apply
    call_result=fixture.DiscoveryTests.call_result
    def setUp(self):
        fixture.DiscoveryTests.setUp(self)
        self.compact=VocabularyDiscovery(self.review,wire_variant="compact-v1")
    def test_same_slot_and_impact_to_claim(self):
        s=self.unknown();original=self.call_result(s)
        calls=[]
        def complete(p):
            calls.append(p);data=json.loads(p["messages"][1]["content"])
            pair=data["unknown"][0]
            target=next(x["target"] for x in pair["alias_targets"] if x["canonical_dimension"]=="audience")
            return reply([{"pair":pair["pair"],"kind":"alias","target":target,
                "quote":"收件人指受众","rationale":"明确同义"}])
        self.assertEqual(self.compact.infer(s,complete,authorize=fixture.yes)["status"],"candidate")
        self.assertEqual(self.compact.infer(s,complete,authorize=fixture.yes)["status"],"cached")
        self.assertEqual(len(calls),1)
        with self.assertRaises(Conflict):self.d.infer(s,lambda p:self.fail("cross variant resend"),authorize=fixture.yes)
        candidate=self.compact.candidate(s,authorize=fixture.yes)
        self.assertEqual(candidate["items"][0]["kind"],"dimension_alias")
        with self.assertRaises(Conflict):self.d.candidate(s,authorize=fixture.yes)
        p=self.compact.impact_preview(s,reviewer="fixture",evidence="可信审核",authorize=fixture.yes)
        self.compact.impact.commit(p,p["review_digest"],approved=True,authorize=fixture.yes)
        self.assertEqual(self.apply(s,self.preview(s))["revision"],2)
        self.assertEqual(self.call_result(s),original)
        with self.compact.store.transaction(write=False) as db:
            self.assertEqual(db.execute("select count(*) from model_calls where slot=?",(SLOT,)).fetchone()[0],1)
    def test_uncertain_no_impact_or_write(self):
        s=self.unknown()
        r=self.compact.infer(s,lambda p:reply([{"pair":"p1","kind":"uncertain","rationale":"依据不足"}]),authorize=fixture.yes)
        self.assertEqual(r["status"],"uncertain")
        with self.assertRaises(Conflict):self.compact.impact_preview(s,reviewer="fixture",evidence="不足",authorize=fixture.yes)
        self.assertEqual(self.v.read(authorize=fixture.yes)["snapshot"]["revision"],1)
        self.assertEqual(self.cap.get(self.target)["revision"],1)
    def test_unknown_variant_rejected(self):
        with self.assertRaises(ValueError):VocabularyDiscovery(self.review,wire_variant="not-a-variant")

if __name__=="__main__":unittest.main()

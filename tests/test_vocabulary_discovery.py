"""Discovery adapter tests use injected fixture responses, never network."""
import json
import unittest
from copy import deepcopy
import test_claim_vocabulary_review as fixture
from synora.vocabulary_discovery import VocabularyDiscovery,NAME,SLOT,_decode
from synora.store import Conflict,encode

def yes():return True
def reply(items):
    return {"choices":[{"finish_reason":"tool_calls","message":{"content":None,
        "tool_calls":[{"type":"function","id":"fixture","function":{"name":NAME,
            "arguments":encode({"items":items})}}]}}],"usage":{"prompt_tokens":80,"completion_tokens":40,"total_tokens":120}}

def item(dim="recipient",val="audit",kind="dimension_alias",cd="audience",cv="audit",quote="收件人指受众"):
    return {"topic":"reports","dimension":dim,"value":val,"kind":kind,"canonical_dimension":cd,
        "canonical_value":cv,"quote":quote,"rationale":"合成案例中的明确说明。"}

class DiscoveryTests(unittest.TestCase):
    open=fixture.VocabularyNativeTests.open
    admit=fixture.VocabularyNativeTests.admit
    infer=fixture.VocabularyNativeTests.infer
    preview=fixture.VocabularyNativeTests.preview
    apply=fixture.VocabularyNativeTests.apply
    extend=fixture.VocabularyNativeTests.extend
    extend_preview=fixture.VocabularyNativeTests.extend_preview
    call_result=fixture.VocabularyNativeTests.call_result
    def setUp(self):
        fixture.VocabularyNativeTests.setUp(self)
        self.d=VocabularyDiscovery(self.review)
    def unknown(self,conditions=(("recipient","audit"),),message="收件人指受众，审计报告用CSV"):
        s,_=self.admit(message);self.infer(s,conditions);return s
    def discover(self,s,items):
        return self.d.infer(s,lambda p:reply(items),authorize=yes)

    def test_alias_to_review_to_claim_preserves_response(self):
        s=self.unknown();original=self.call_result(s)
        initial=self.v.read(authorize=yes);state=self.cap.get(self.target);requests=[]
        def complete(payload):
            requests.append(payload)
            self.assertEqual(payload["max_tokens"],512)
            self.assertTrue(payload["tools"][0]["function"]["strict"])
            data=json.loads(payload["messages"][1]["content"])
            self.assertEqual(set(data),{"observation","claims","unknown","vocabulary"})
            self.assertEqual(data["unknown"],[{"topic":"reports","dimension":"recipient","value":"audit"}])
            return reply([item()])
        self.assertEqual(self.d.infer(s,complete,authorize=yes)["status"],"candidate")
        self.assertEqual(self.d.infer(s,complete,authorize=yes)["status"],"cached")
        self.assertEqual(len(requests),1)
        self.assertEqual(self.v.read(authorize=yes),initial)
        self.assertEqual(self.cap.get(self.target),state)
        c=self.d.candidate(s,authorize=yes);self.assertFalse(c["applied"])
        p=self.d.impact_preview(s,reviewer="fixture",evidence="明确语义经审核。",authorize=yes)
        evidence=json.loads(p["review"]["proposal"]["snapshot"]["change"]["evidence"])
        self.assertEqual(evidence["discovery_result_sha256"],c["result_sha256"])
        self.assertEqual(evidence["source_event"],s)
        with self.assertRaises(PermissionError):self.d.impact.commit(p,p["review_digest"],approved=False,authorize=yes)
        self.d.impact.commit(p,p["review_digest"],approved=True,authorize=yes)
        r=self.apply(s,self.preview(s))
        self.assertEqual(r["revision"],2)
        self.assertEqual(self.call_result(s),original)
        self.assertEqual(self.cap.get(self.target)["attrs"]["records"][0]["conditions"],{"recipient":"audit"})
        with self.d.store.transaction(write=False) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM model_calls").fetchone()[0],2)

    def test_new_dimension_and_value(self):
        s=self.unknown((("medium","paper"),("audience","staff")),"纸质媒介，工作人员专用报告。")
        items=[item("medium","paper","new_dimension","medium","paper","纸质媒介"),
               item("audience","staff","new_value","audience","staff","工作人员专用")]
        self.assertEqual(self.discover(s,items)["status"],"candidate")
        c=self.d.candidate(s,authorize=yes)
        self.assertEqual(c["spec"]["reports"]["medium"]["values"],{"paper":[]})
        self.assertIn("staff",c["spec"]["reports"]["audience"]["values"])

    def test_value_alias(self):
        s=self.unknown((("audience","reviewer"),),"这里reviewer与audit是同一受众。")
        self.assertEqual(self.discover(s,[item("audience","reviewer","value_alias","audience","audit","reviewer与audit是同一受众")])["status"],"candidate")
        c=self.d.candidate(s,authorize=yes)
        self.assertEqual(c["spec"]["reports"]["audience"]["values"]["audit"],["reviewer"])

    def test_uncertainty_no_impact(self):
        s=self.unknown()
        self.assertEqual(self.discover(s,[item(kind="uncertain",cd="",cv="",quote="")])["status"],"uncertain")
        self.assertEqual(self.d.candidate(s,authorize=yes)["status"],"uncertain")
        with self.assertRaises(Conflict):self.d.impact_preview(s,reviewer="fixture",evidence="不充分",authorize=yes)
        self.assertEqual(self.v.read(authorize=yes)["snapshot"]["revision"],1)

    def test_unrelated_or_invented_quote_and_permission_fields_invalid(self):
        s=self.unknown()
        bad=item(quote="并不存在的原文")
        self.assertEqual(self.discover(s,[bad])["status"],"invalid")
        self.assertEqual(self.discover(s,[item()])["status"],"cached")
        with self.assertRaises(Conflict):self.d.candidate(s,authorize=yes)
        with self.d.store.transaction(write=False) as db:
            _,data,_,_=self.d._request(db,s)
        for bad in ([item(dim="other")],[{**item(),"approved":True}],[],[item(),item()],
                    [item(kind="new_dimension")],[item(kind="dimension_alias",cv="ordinary")]):
            self.assertEqual(_decode(reply(bad),data)["status"],"invalid")

    def test_no_unknown_no_call(self):
        s=self.unknown((("audience","audit"),))
        with self.assertRaises(Conflict):self.d.infer(s,lambda p:self.fail("no discovery"),authorize=yes)
        with self.d.store.transaction(write=False) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM model_calls WHERE slot=?",(SLOT,)).fetchone()[0],0)

    def test_denied_or_uncertain_transport_no_resend(self):
        s=self.unknown()
        with self.assertRaises(PermissionError):self.d.infer(s,lambda p:self.fail(),authorize=lambda:False)
        def fail(p):raise TimeoutError("fixture")
        self.assertEqual(self.d.infer(s,fail,authorize=yes)["status"],"uncertain_transport")
        with self.assertRaises(Conflict):self.d.infer(s,lambda p:self.fail(),authorize=yes)
        with self.assertRaises(Conflict):self.d.candidate(s,authorize=yes)

    def test_vocabulary_changed_during_discovery_stale_result(self):
        s=self.unknown()
        def complete(p):
            self.extend();return reply([item()])
        self.assertEqual(self.d.infer(s,complete,authorize=yes)["status"],"candidate")
        with self.assertRaises(Conflict):self.d.candidate(s,authorize=yes)
        with self.assertRaises(Conflict):self.d.infer(s,lambda p:self.fail(),authorize=yes)

    def test_incomplete_disposition_and_mixed_response(self):
        s=self.unknown((("medium","paper"),("audience","staff")),"纸质媒介，工作人员专用报告。")
        with self.d.store.transaction(write=False) as db:_,data,_,_=self.d._request(db,s)
        only=item("medium","paper","new_dimension","medium","paper","纸质媒介")
        self.assertEqual(_decode(reply([only]),data)["status"],"invalid")
        raw=reply([only,item("audience","staff","new_value","audience","staff","工作人员专用")])
        raw["choices"][0]["message"]["content"]="额外文字"
        self.assertEqual(_decode(raw,data)["status"],"invalid")

if __name__=="__main__":unittest.main()

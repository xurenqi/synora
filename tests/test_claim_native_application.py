import json
import tempfile
import unittest
from pathlib import Path
from copy import deepcopy
from unittest.mock import patch
from synora.chat import Chat
from synora.cognition import CognitiveSpaces
from synora.store import Store,Conflict,encode
from synora.claim_application import ClaimApplication,KIND,EMPTY
from synora.claim_native_application import NativeApplication,SLOT
from synora.claim_native_contract import FUNCTION_NAME, request_payload, PROMPT_NATIVE, PROMPT_NATIVE_SCOPE_V2
from synora.scope_vocabulary import ScopeVocabulary

def yes():return True
def no():return False
def response(edits,labels=()):
    return {"choices":[{"finish_reason":"tool_calls","message":{"content":None,
        "tool_calls":[{"type":"function","id":"fixture","function":{"name":FUNCTION_NAME,
            "arguments":encode({"edits":edits,"nonpersistent":list(labels)})}}]}}],
        "usage":{"prompt_tokens":120,"completion_tokens":40,"total_tokens":160}}
class NativeIntegrationTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name)
        self.chat=Chat(Store(self.root/"chat.db"));self.ai=self.chat.member("Fixture","ai")
        self.spaces=CognitiveSpaces(self.chat,self.root/"private");self.spaces.provision(self.ai)
        self.cap=self.spaces.bind(self.ai,"fixture",writable=True)
        self.target=self.cap.create(KIND,"",EMPTY)["id"]
        self.app=self.open();self.native=NativeApplication(self.app)
    def open(self):
        return ClaimApplication(self.spaces,self.ai,target=self.target,sources=["fixture"],after_event=0)
    def admit(self,message="以后报告用CSV"):
        b=self.spaces.record_evidence(self.ai,"observation",message,source="fixture")
        seq=next(e["seq"] for e in self.cap.events() if e["topic"]=="block.changed" and e["payload"]["id"]==b["id"])
        self.app.admit(seq,authorize=yes)
        return seq,b
    def proposal(self,payload,key="format"):
        data=json.loads(payload["messages"][1]["content"])
        self.assertEqual(set(data),{"at","observation","claims"})
        self.assertEqual(payload["max_tokens"],512)
        self.assertIs(payload["tools"][0]["function"]["strict"],True)
        return response([{"op":"add","claim":{"key":key,"topic":"reports","text":"报告使用CSV",
            "epistemic":"stated","conditions":[],"from":data["at"],"until":""}}],["current_turn"])
    def infer(self,s,fn=None):
        return self.native.infer(s,fn or self.proposal,authorize=yes)
    def commit(self,s):
        v=self.native.preview(s,authorize=yes)
        return self.native.apply(s,v["native_review_digest"],approved=True,authorize=yes)
    def test_bound_receipt_exact_replay_after_reopen(self):
        s,b=self.admit();calls=[]
        def complete(p):calls.append(deepcopy(p));return self.proposal(p)
        self.assertEqual(self.infer(s,complete)["status"],"done")
        self.assertEqual(self.infer(s,complete)["status"],"cached")
        self.assertEqual(len(calls),1)
        v=self.native.preview(s,authorize=yes)
        self.assertEqual(self.cap.get(self.target)["revision"],1)
        with self.assertRaises(Conflict):self.native.apply(s,"incorrect",approved=True,authorize=yes)
        r=self.native.apply(s,v["native_review_digest"],approved=True,authorize=yes)
        self.assertEqual(r["revision"],2)
        self.assertEqual(r["native_call"]["native_review_digest"],v["native_review_digest"])
        self.assertEqual(self.cap.get(self.target)["attrs"]["records"][0]["evidence_id"],b["id"])
        reopened=NativeApplication(self.open())
        self.assertEqual(reopened.apply(s,v["native_review_digest"],approved=True,authorize=yes),r)
        with self.assertRaises(Conflict):reopened.apply(s,"wrong",approved=True,authorize=yes)
        with self.assertRaises(Conflict):self.app.apply(s,encode(v["proposal"]),v["review_digest"],approved=True,authorize=yes)
        with self.app.store.transaction(write=False) as db:
            self.assertEqual(db.execute("select count(*) from model_calls").fetchone()[0],1)
            self.assertEqual(db.execute("select count(*) from usage").fetchone()[0],1)
            self.assertEqual(db.execute("pragma quick_check").fetchone()[0],"ok")
    def test_existing_claim_replacement_uses_private_metadata(self):
        first,original=self.admit()
        self.infer(first);self.commit(first)
        old=deepcopy(self.cap.get(self.target)["attrs"]["records"][0])
        seq,evidence=self.admit("以后报告改用XLSX")
        def complete(payload):
            data=json.loads(payload["messages"][1]["content"])
            record=data["claims"][0]
            # The provider receives no source or internal closure metadata.
            self.assertEqual(set(record),{"record","key","topic","text","epistemic","conditions","from","until"})
            self.assertEqual(record["record"],old["record"])
            claim={k:record[k] for k in ("key","topic","text","epistemic","conditions","from","until")}
            claim.update(text="报告使用XLSX",conditions=[],until="")
            claim["from"]=data["at"]
            return response([{"op":"replace","record":record["record"],"claim":claim}])
        result=self.infer(seq,complete)
        self.assertEqual(result["proposal_status"],"preview")
        receipt=self.commit(seq)
        self.assertEqual(receipt["revision"],3)
        records=self.cap.get(self.target)["attrs"]["records"]
        self.assertEqual(len(records),2)
        self.assertEqual(records[0]["text"],old["text"])
        self.assertEqual(records[0]["closed_by"]["source_event"],seq)
        self.assertEqual(records[1]["text"],"报告使用XLSX")
        self.assertEqual(records[1]["evidence_id"],evidence["id"])
        self.assertEqual(self.cap.get(original["id"]),original)
        self.assertEqual(self.cap.get(evidence["id"]),evidence)
    def test_malformed_return_terminal_not_no_change(self):
        s,b=self.admit();r=self.infer(s,lambda p:{"choices":[]})
        self.assertEqual(r["proposal_status"],"invalid_envelope")
        self.assertEqual(self.infer(s,lambda p:self.fail())["status"],"cached")
        with self.assertRaises(Conflict):self.native.preview(s,authorize=yes)
        self.assertEqual(self.cap.get(self.target)["revision"],1)
    def test_uncertain_no_resend(self):
        s,b=self.admit()
        def fail(p):raise TimeoutError("fixture")
        self.assertEqual(self.infer(s,fail)["status"],"uncertain")
        with self.assertRaises(Conflict):self.infer(s,lambda p:self.fail())
        with self.assertRaises(Conflict):self.native.preview(s,authorize=yes)
    def test_pending_no_resend_and_revoked_before_transport(self):
        s,b=self.admit();checks=iter([True,False])
        with self.assertRaises(PermissionError):
            self.native.infer(s,lambda p:self.fail(),authorize=lambda:next(checks))
        with self.assertRaises(Conflict):self.infer(s,lambda p:self.fail())
        self.assertEqual(self.cap.get(self.target)["revision"],1)
    def test_revoked_during_inference_not_applied(self):
        s,b=self.admit()
        def complete(p):
            self.app.revoke(s,authorize=yes)
            return self.proposal(p)
        self.assertEqual(self.infer(s,complete)["status"],"done")
        with self.assertRaises(Conflict):self.native.preview(s,authorize=yes)
        self.assertEqual(self.cap.get(self.target)["revision"],1)
    def test_stale_during_inference_not_applied(self):
        s,b=self.admit();other,_=self.admit("其他认知")
        def complete(p):
            self.infer(other,lambda q:self.proposal(q,"other"))
            self.commit(other)
            return self.proposal(p)
        self.assertEqual(self.infer(s,complete)["status"],"done")
        with self.assertRaises(Conflict):self.native.preview(s,authorize=yes)
        self.assertEqual(self.cap.get(self.target)["revision"],2)
    def test_fingerprint_mismatch_rejected(self):
        s,b=self.admit();self.infer(s)
        with self.app.store.transaction() as db:
            db.execute("update model_calls set fingerprint=? where slot=?",("bad",SLOT))
        with self.assertRaises(Conflict):self.native.preview(s,authorize=yes)
    def test_changed_result_invalidates_existing_approval(self):
        s,b=self.admit();self.infer(s)
        approved=self.native.preview(s,authorize=yes)
        before=self.cap.get(self.target)
        with self.app.store.transaction() as db:
            row=db.execute("select result from model_calls where slot=?",(SLOT,)).fetchone()
            original=row["result"]
            changed=json.loads(original)
            value=json.loads(changed["text"])
            value["proposal"]["edits"][0]["claim"]["text"]="报告改用其他格式"
            changed["text"]=encode(value)
            db.execute("update model_calls set result=? where slot=?",(encode(changed),SLOT))
        with self.assertRaises(Conflict):
            self.native.apply(s,approved["native_review_digest"],approved=True,authorize=yes)
        self.assertEqual(self.cap.get(self.target),before)
        with self.app.store.transaction() as db:
            db.execute("update model_calls set result=? where slot=?",(original,SLOT))
        # Restore only the deliberately modified synthetic fixture, then use
        # the original approval. There must be no additional inference.
        self.assertEqual(self.native.apply(s,approved["native_review_digest"],approved=True,authorize=yes)["revision"],2)
        with self.app.store.transaction() as db:
            row=db.execute("select result from model_calls where slot=?",(SLOT,)).fetchone()
            changed=json.loads(row["result"])
            changed["usage"]={"total_tokens":999}
            db.execute("update model_calls set result=? where slot=?",(encode(changed),SLOT))
        with self.assertRaises(Conflict):
            self.native.apply(s,approved["native_review_digest"],approved=True,authorize=yes)
        self.assertEqual(self.cap.get(self.target)["revision"],2)
    def test_no_change_actual_receipt_without_revision(self):
        s,b=self.admit("今天好")
        self.infer(s,lambda p:response([],["current_turn"]))
        r=self.commit(s)
        self.assertEqual(r["status"],"no_change")
        self.assertEqual(r["revision"],1)
        self.assertIn("native_call",r)
    def test_approval_and_transaction_rollback(self):
        s,b=self.admit();self.infer(s);v=self.native.preview(s,authorize=yes)
        with self.assertRaises(PermissionError):self.native.apply(s,v["native_review_digest"],approved=False,authorize=yes)
        with self.assertRaises(PermissionError):self.native.apply(s,v["native_review_digest"],approved=True,authorize=no)
        with patch.object(self.app,"_finish",side_effect=RuntimeError("injected")):
            with self.assertRaises(RuntimeError):self.native.apply(s,v["native_review_digest"],approved=True,authorize=yes)
        self.assertEqual(self.cap.get(self.target)["revision"],1)
        self.assertEqual(self.commit(s)["revision"],2)

    def test_scope_candidate_does_not_change_default_request(self):
        case={"at":"2026-12-03T10:00:00+00:00","message":"测试","claims":[]}
        original=request_payload(case)
        candidate=request_payload(case,prompt_variant="scope-v2")
        self.assertEqual(original,request_payload(case,prompt_variant="v1"))
        self.assertEqual(original["messages"][0]["content"],PROMPT_NATIVE)
        self.assertEqual(candidate["messages"][0]["content"],PROMPT_NATIVE_SCOPE_V2)
        self.assertNotEqual(original,candidate)
        candidate["messages"][0]=original["messages"][0]
        self.assertEqual(original,candidate)
        with self.assertRaises(ValueError):request_payload(case,prompt_variant="unknown")

    def test_scope_candidate_cannot_reuse_old_admission_with_changed_prompt(self):
        seq,_=self.admit()
        self.infer(seq)
        candidate=NativeApplication(self.open(),prompt_variant="scope-v2")
        with self.assertRaises(Conflict):
            candidate.infer(seq,lambda p:self.fail("changed prompt must not resend"),authorize=yes)
        with self.assertRaises(Conflict):candidate.preview(seq,authorize=yes)
        self.assertEqual(self.native.preview(seq,authorize=yes)["revision"],2)

    def test_scope_candidate_reviewed_split_fixture_and_reopen(self):
        seq,_=self.admit()
        self.infer(seq);self.commit(seq)
        s,evidence=self.admit("今后普通报告默认PDF，审计人员用XLSX。这次先给PNG预览。")
        candidate=NativeApplication(self.open(),prompt_variant="scope-v2")
        calls=[]
        def complete(payload):
            calls.append(1)
            self.assertEqual(payload["messages"][0]["content"],PROMPT_NATIVE_SCOPE_V2)
            d=json.loads(payload["messages"][1]["content"])
            old=d["claims"][0]
            c={k:old[k] for k in ("key","topic","epistemic")}
            c.update(text="普通报告使用PDF",conditions=[],until="",**{"from":d["at"]})
            scoped={**c,"text":"审计人员使用XLSX","conditions":[{"key":"recipient","value":"audit"}]}
            return response([{"op":"replace","record":old["record"],"claim":c},
                             {"op":"add","claim":scoped}],["current_turn"])
        self.assertEqual(candidate.infer(s,complete,authorize=yes)["proposal_status"],"preview")
        self.assertEqual(candidate.infer(s,complete,authorize=yes)["status"],"cached")
        self.assertEqual(calls,[1])
        with self.assertRaises(Conflict):self.native.preview(s,authorize=yes)
        v=candidate.preview(s,authorize=yes)
        self.assertEqual(self.cap.get(self.target)["revision"],2)
        r=candidate.apply(s,v["native_review_digest"],approved=True,authorize=yes)
        reopened=NativeApplication(self.open(),prompt_variant="scope-v2")
        self.assertEqual(reopened.apply(s,v["native_review_digest"],approved=True,authorize=yes),r)
        self.assertEqual(r["revision"],3)
        records=self.cap.get(self.target)["attrs"]["records"]
        self.assertEqual(len(records),3)
        self.assertTrue(records[0]["until"])
        self.assertTrue(all(x["evidence_id"]==evidence["id"] for x in records[1:]))
        voc=ScopeVocabulary({"reports":{"recipient":{"aliases":[],"values":{"ordinary":[],"audit":[]}}}})
        def select(context):
            return self.app.select(vocabulary=voc,topics=["reports"],at=records[1]["from"],
                                   contexts={"reports":context},authorize=yes)
        self.assertEqual(select({"recipient":"ordinary"})["claims"][0]["text"],"普通报告使用PDF")
        self.assertEqual(select({"recipient":"audit"})["claims"][0]["text"],"审计人员使用XLSX")
        self.assertTrue(any(x["key"]=="format" and x["reason"]=="incomplete_context" for x in select({})["blocked"]))
        self.assertFalse(any("PNG" in x["text"] for x in records))

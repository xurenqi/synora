import copy
import json
import unittest
from synora.claim_view import ClaimView
from synora.claim_proposal import ProposalReview
from synora.store import Conflict

T0="2026-11-01T00:00:00+08:00"
T1="2026-11-02T00:00:00+08:00"
T2="2026-11-03T00:00:00+08:00"

def view(n=4):
    return ClaimView({"current_revision":n,"history_truncated":False,
        "revisions":[{"revision":i,"body_bytes":0 if i==1 else 100,
          "attrs_bytes":2,"lineage":"not_linked" if i==1 else "observation_linked",
          "feedback_event":None if i==1 else i*3,"review_signals":[]}
          for i in range(1,n+1)]})
def add(key,text,start=T1,**kw):
    return {"op":"add","claim":{"key":key,"topic":"programming","text":text,
        "epistemic":"stated","conditions":{},"from":start,"until":None,**kw}}
def close(record,at=T1):return {"op":"close","record":record,"at":at}
def encode(*edits):return json.dumps({"edits":list(edits)},ensure_ascii=False)
def session(v,observation="更正学习方向"):
    return ProposalReview(v,observation=observation,observed_at=T1)

class ClaimProposalTests(unittest.TestCase):
    def test_preview_and_exact_approval_preserve_other_records(self):
        v=view();v.apply(2,[add("approach","项目优先",T0),add("pacing","一次一道",T0)])
        s=session(v);before=v.history()
        p=s.preview(encode(close("r2.1"),add("approach","基础语法优先")))
        self.assertEqual(v.history(),before)
        self.assertEqual(p["after"]["records"][-1]["feedback_event"],9)
        with self.assertRaises(PermissionError):s.accept(p["review_digest"],approved=False)
        with self.assertRaises(Conflict):s.accept("wrong",approved=True)
        r=s.accept(p["review_digest"],approved=True)
        self.assertEqual(r["history"],p["after"]);self.assertFalse(r["production_write"])
        self.assertEqual(v.history()["records"][1],before["records"][1])
        with self.assertRaises(Conflict):s.accept(p["review_digest"],approved=True)

    def test_no_change_does_not_invent_revision_or_receipt(self):
        v=view();s=session(v);before=v.history()
        p=s.preview('{"no_change":true}')
        self.assertEqual(p["before"],p["after"])
        self.assertEqual(s.accept(p["review_digest"],approved=True)["status"],"no_change")
        self.assertEqual(v.history(),before)

    def test_malformed_and_authority_fields_rejected(self):
        v=view();s=session(v)
        for raw in ('{"no_change":1}','{"no_change":true,"approved":true}',
                    '{"no_change":true,"no_change":false}','{"edits":[]}',
                    '{"edits":[{"op":"delete","record":"r2.1"}]}',
                    '{"edits":[{"op":"close","record":"r999.1","at":"2026-11-02T00:00:00+08:00"}]}',
                    encode(add("x","x",feedback_event=99)),encode(add("x","x",epistemic="verified")),
                    encode(*[add("x"+str(i),"x") for i in range(9)]),
                    "```json\n{}\n```","x"*16385):
            with self.subTest(raw=raw[:80]),self.assertRaises((ValueError,Conflict)):s.preview(raw)
        self.assertEqual(v.revision,1)

    def test_stale_and_replaced_preview_rejected(self):
        v=view();s=session(v)
        a=s.preview(encode(add("a","one")));b=s.preview(encode(add("b","two")))
        with self.assertRaises(Conflict):s.accept(a["review_digest"],approved=True)
        with self.assertRaises(ValueError):s.preview("invalid")
        with self.assertRaises(Conflict):s.accept(b["review_digest"],approved=True)
        p=s.preview(encode(add("a","one")))
        v.apply(2,[add("other","another")])
        with self.assertRaises(Conflict):s.accept(p["review_digest"],approved=True)

    def test_preview_rejects_retroactive_and_partial_batch(self):
        v=view();v.apply(2,[add("approach","old",T0)])
        s=session(v);before=v.history()
        for edits in ([add("new","new",T0)],[close("r2.1",T0)],
                      [close("r2.1"),close("r2.1")],
                      [add("new","new"),add("approach","duplicate")]):
            with self.assertRaises(Conflict):s.preview(encode(*edits))
        self.assertEqual(v.history(),before)

    def test_input_is_scoped_and_digest_binds_observation(self):
        v=view();v.apply(2,[add("old","OLD_PRIVATE",T0),add("active","current",T0)])
        v.apply(3,[close("r2.1")])
        a=session(v,"观察一");b=session(v,"观察二")
        data=json.loads(a.messages()[1]["content"])
        self.assertEqual(set(data),{"at","observation","claims"})
        self.assertEqual([r["record"] for r in data["claims"]],["r2.2"])
        self.assertNotIn("OLD_PRIVATE",json.dumps(data))
        self.assertNotIn("feedback_event",json.dumps(data))
        with self.assertRaises(Conflict):a.preview(encode(close("r2.1",T2)))
        p=a.preview('{"no_change":true}');q=b.preview('{"no_change":true}')
        self.assertNotEqual(p["review_digest"],q["review_digest"])

    def test_input_and_preview_defensive_copy(self):
        v=view();s=session(v);p=s.preview(encode(add("x","original")))
        p["proposal"]["edits"][0]["claim"]["text"]="tampered"
        p["after"]["records"][0]["text"]="tampered"
        r=s.accept(p["review_digest"],approved=True)
        self.assertEqual(r["history"]["records"][0]["text"],"original")

    def test_audit_required_for_edit_not_no_change(self):
        v=view(1);s=session(v)
        with self.assertRaises(Conflict):s.preview(encode(add("x","new")))
        self.assertEqual(s.preview('{"no_change":true}')["status"],"no_change")

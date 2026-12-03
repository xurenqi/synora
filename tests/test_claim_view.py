import copy
import unittest
from synora.claim_view import ClaimView
from synora.store import Conflict

T0="2026-11-01T00:00:00+08:00"
T1="2026-11-02T00:00:00+08:00"
T2="2026-11-03T00:00:00+08:00"
T3="2026-11-04T00:00:00+08:00"

def audited(n=5):
    return {"current_revision":n,"history_truncated":False,"revisions":[
        {"revision":i,"body_bytes":0 if i==1 else 100,"attrs_bytes":2,
         "lineage":"not_linked" if i==1 else "observation_linked",
         "feedback_event":None if i==1 else i*3,"review_signals":[]}
        for i in range(1,n+1)]}

def add(key,text,*,topic="programming",conditions=None,start=T0,end=None,epistemic="stated"):
    return {"op":"add","claim":{"key":key,"text":text,"epistemic":epistemic,
        "topic":topic,"conditions":conditions or {},"from":start,"until":end}}
def close(record,at=T1):
    return {"op":"close","record":record,"at":at}

class ClaimViewTests(unittest.TestCase):
    def test_correction_preserves_other_claim_and_old_record(self):
        v=ClaimView(audited(4))
        v.apply(2,[add("approach","项目式学习")])
        v.apply(3,[add("pacing","一次一道题")])
        v.apply(4,[close("r2.1"),add("approach","基础语法优先",start=T1)])
        self.assertEqual([c["text"] for c in v.select(topics=["programming"],at=T0)["claims"]],
            ["项目式学习","一次一道题"])
        r=v.select(topics=["programming"],at=T1)
        self.assertEqual([c["text"] for c in r["claims"]],["基础语法优先","一次一道题"])
        self.assertTrue(r["complete"])
        self.assertEqual(r["claims"][1]["source_revision"],3)
        self.assertEqual(v.history()["records"][0]["closed_by"]["feedback_event"],12)

    def test_duplicate_or_bad_edit_is_atomic(self):
        v=ClaimView(audited())
        v.apply(2,[add("approach","项目式")])
        prior=v.history()
        with self.assertRaises(Conflict):
            v.apply(3,[add("unrelated","another"),add("approach","duplicate",start=T1)])
        self.assertEqual(v.history(),prior)
        with self.assertRaises(ValueError):
            v.apply(3,[close("r2.1"),{"op":"delete","record":"r2.1"}])
        self.assertEqual(v.history(),prior)
        with self.assertRaises(Conflict):v.apply(4,[add("next","skip")])

    def test_specific_scope_future_and_temporary_exception(self):
        v=ClaimView(audited(4))
        v.apply(2,[add("language","Python 3")])
        v.apply(3,[add("language","C",conditions={"project":"microcontroller"})])
        v.apply(4,[add("language","C++",conditions={"project":"microcontroller","sdk":"cpp"},start=T1,end=T2)])
        def selected(at,context):return v.select(topics=["programming"],at=at,context=context)["claims"][0]["text"]
        c={"project":"microcontroller","sdk":"cpp"}
        self.assertEqual(selected(T0,c),"C")
        self.assertEqual(selected(T1,c),"C++")
        self.assertEqual(selected(T2,c),"C")
        self.assertEqual(selected(T1,{}),"Python 3")

    def test_incomparable_conditions_report_conflict_and_unrelated_topics_excluded(self):
        v=ClaimView(audited(3))
        v.apply(2,[add("language","Python"),add("language","C",conditions={"project":"embedded"}),
                   add("rounding","two decimals",topic="reports")])
        v.apply(3,[add("language","Rust",conditions={"sdk":"rust"})])
        r=v.select(topics=["programming"],at=T0,context={"project":"embedded","sdk":"rust"})
        self.assertEqual(r["claims"],[])
        self.assertEqual(r["conflicts"][0]["records"],["r2.2","r3.1"])
        self.assertEqual(v.select(topics=["reports"],at=T0)["claims"][0]["text"],"two decimals")

    def test_explicit_exclusion_preserves_history_and_unrelated_claim(self):
        v=ClaimView(audited(3))
        v.apply(2,[add("green","green",topic="design"),add("rounding","two decimals",topic="reports")])
        v.apply(3,[close("r2.1")])
        self.assertEqual(v.select(topics=["design"],at=T1)["claims"],[])
        self.assertEqual(len(v.history()["records"]),2)
        self.assertEqual(v.select(topics=["reports"],at=T1)["claims"][0]["text"],"two decimals")

    def test_provenance_only_from_audit_and_defensive_copies(self):
        a=audited(2);a["revisions"][1]["review_signals"]=["model_reference_differs_from_admission"]
        v=ClaimView(a);a["revisions"][1]["feedback_event"]=99
        e=add("claim","unverified report",epistemic="reported")
        bad=copy.deepcopy(e);bad["claim"]["feedback_event"]=99
        with self.assertRaises(ValueError):v.apply(2,[bad])
        v.apply(2,[e])
        e["claim"]["text"]="changed"
        r=v.history();r["records"][0]["text"]="changed"
        self.assertEqual(v.history()["records"][0]["text"],"unverified report")
        self.assertEqual(v.history()["records"][0]["feedback_event"],6)

    def test_incomplete_dirty_or_nonempty_history_refused(self):
        for key,value in (("history_truncated",True),("current_revision",3)):
            a=audited(2);a[key]=value
            with self.assertRaises(ValueError):ClaimView(a)
        a=audited(2);a["revisions"][0]["body_bytes"]=5
        with self.assertRaises(Conflict):ClaimView(a)
        a=audited(2);a["revisions"][1]["review_signals"]=["observation_lineage_mismatch"]
        v=ClaimView(a)
        with self.assertRaises(Conflict):v.apply(2,[add("claim","x")])

    def test_temporal_validation_budget_and_topic_stability(self):
        v=ClaimView(audited(3))
        with self.assertRaises(ValueError):v.apply(2,[add("claim","x",start="2026-11-01")])
        with self.assertRaises(ValueError):v.apply(2,[add("claim","x",start=T1,end=T0)])
        v.apply(2,[add("a","one"),add("b","two")])
        r=v.select(topics=["programming"],at=T0,limit=1)
        self.assertEqual(r["omitted"],1);self.assertFalse(r["complete"])
        with self.assertRaises(Conflict):v.apply(3,[add("a","one",topic="other",conditions={"mode":"x"})])

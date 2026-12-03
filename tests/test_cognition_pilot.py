import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from copy import deepcopy
from evals.cognition_review import read_json
from evals.cognition_pilot import plan,run,PILOT,MAX_TOKENS
from synora.runtime import Reply
from synora.store import encode

class Fixture:
    name="mock";model="fixture";max_tokens=MAX_TOKENS;structured=False
    def __init__(self,fail=None,invalid=None):
        self.calls=[];self.fail=fail;self.invalid=invalid
    async def complete(self,messages):
        self.calls.append(deepcopy(messages));n=len(self.calls)
        if n==self.fail:raise TimeoutError("simulated transport failure")
        if n==self.invalid:return Reply('{"no_change":1}',{})
        data=json.loads(messages[1]["content"])
        if "claims" in data and "更正一下" in data["observation"]:
            old=data["claims"][0]
            p={"edits":[{"op":"close","record":old["record"],"at":data["at"]},
              {"op":"add","claim":{"key":old["key"],"topic":old["topic"],
                "text":"以后电路先从公式推导开始","epistemic":"stated",
                "conditions":{},"from":data["at"],"until":None}}]}
        else:p={"no_change":True}
        return Reply(encode(p),{"prompt_tokens":100,"completion_tokens":20,"total_tokens":120})

class PilotTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        self.root=Path(t.name)/"run"
        self.suite=read_json(Path(__file__).resolve().parents[1]/"evals"/"cognition_quality_v1.json")
    def test_plan_exact_suite_and_prestate(self):
        p=plan(self.suite)
        self.assertEqual([c["id"] for c in p["cases"]],list(PILOT))
        self.assertEqual(p["max_calls"],8)
        for c in p["cases"]:
            self.assertEqual([s["text"] for s in c["state"]],[s["text"] for s in c["claims"]])
            self.assertEqual([s["status"] for s in c["state"]],[s["epistemic"] for s in c["claims"]])
        self.assertEqual([c["arms"][0] for c in p["cases"]],["whole","claims","whole","claims"])
        bad=deepcopy(self.suite);bad["cases"][0]["message"]+="!"
        with self.assertRaises(ValueError):plan(bad)
    async def test_eight_paired_calls_persist_real_local_events_and_preview(self):
        m=Fixture();rows=await run(self.suite,self.root,m,run_id="unit",allow_model_calls=True)
        self.assertEqual(len(m.calls),8);self.assertEqual(len(rows),8)
        for c in plan(self.suite)["cases"]:
            for arm in c["arms"]:
                folder=self.root/(c["id"]+"-"+arm)
                req=read_json(folder/"request.json")
                d=json.loads(req["messages"][1]["content"])
                if arm=="claims":
                    self.assertEqual(set(d),{"at","observation","claims"})
                    self.assertEqual(d["observation"],c["message"])
                    self.assertEqual(d["at"],c["at"])
                else:
                    self.assertEqual(d["blocks"][1]["body"],c["message"])
                    self.assertEqual(d["blocks"][1]["attrs"]["observed_at"],c["at"])
                    self.assertEqual(d["blocks"][0]["body"],"\n".join(s["text"] for s in c["state"]))
                with sqlite3.connect(folder/"pilot.sqlite3") as db:
                    self.assertEqual(db.execute("select count(*) from model_calls where status='done'").fetchone(),(1,))
                    self.assertEqual(db.execute("select topic from events where seq=?",(req["event"],)).fetchone(),("block.changed",))
                    self.assertEqual(db.execute("select count(*) from revisions where revision>1").fetchone(),(0,))
                res=read_json(folder/"result.json")
                self.assertFalse(res["applied"]);self.assertEqual(res["semantic_quality"],"unknown")
                self.assertEqual(res["usage"]["total_tokens"],120)
        r=next(r for r in rows if r["id"]=="Q03" and r["arm"]=="claims")
        self.assertEqual(r["status"],"preview");self.assertEqual(r["after"][1],r["before"][1])
        self.assertEqual(r["after"][-1]["origin"],"unreviewed_synthetic_proposal")
        self.assertNotIn("feedback_event",r["after"][-1])
        self.assertEqual(r["after"][-1]["observation_event"],r["observation_event"])
        with self.assertRaises(FileExistsError):await run(self.suite,self.root,m,run_id="unit",allow_model_calls=True)
        self.assertEqual(len(m.calls),8)
    async def test_uncertainty_stops_without_retry_or_replay(self):
        m=Fixture(fail=3);r=await run(self.suite,self.root,m,run_id="unit",allow_model_calls=True)
        self.assertEqual(len(m.calls),3);self.assertEqual(r[-1]["status"],"transport_uncertain")
        self.assertEqual(read_json(self.root/"result.json")["unattempted"],5)
        with sqlite3.connect(self.root/"Q03-claims"/"pilot.sqlite3") as db:
            self.assertEqual(db.execute("select status from model_calls").fetchone(),("uncertain",))
    async def test_invalid_proposal_is_not_no_change(self):
        m=Fixture(invalid=1);r=await run(self.suite,self.root,m,run_id="unit",allow_model_calls=True)
        self.assertEqual(r[0]["status"],"invalid_proposal")
        self.assertEqual(r[0]["before"],r[0]["after"])
        self.assertEqual(len(m.calls),8)
    async def test_explicit_allowance_and_exact_budget(self):
        m=Fixture()
        with self.assertRaises(PermissionError):await run(self.suite,self.root,m,run_id="unit")
        m.max_tokens=1024
        with self.assertRaises(ValueError):await run(self.suite,self.root,m,run_id="unit",allow_model_calls=True)
        self.assertFalse(self.root.exists());self.assertEqual(m.calls,[])

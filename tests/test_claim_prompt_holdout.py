import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from copy import deepcopy
from evals.claim_prompt_holdout import plan,run,holdout,AT
from evals.cognition_pilot import _claims,MAX_TOKENS
from evals.cognition_review import fingerprint
from synora.claim_proposal import PROMPT,PROMPT_V2
from synora.claim_view import select_records
from synora.runtime import Reply
from synora.store import encode

def added(old,text,conditions):
    return {"op":"add","claim":{"key":old["key"],"topic":old["topic"],
        "text":text,"epistemic":"stated","conditions":conditions,"from":AT,"until":None}}

class Mock:
    name="mock";model="fixture";max_tokens=MAX_TOKENS;structured=False
    def __init__(self,fail=None):self.calls=[];self.fail=fail
    async def complete(self,messages):
        self.calls.append(deepcopy(messages))
        if len(self.calls)==self.fail:raise TimeoutError("fixture")
        return Reply('{"no_change":true}',{"prompt_tokens":100,"completion_tokens":6,"total_tokens":106})

class HoldoutTests(unittest.IsolatedAsyncioTestCase):
    def test_plan_frozen_pairs_and_prompt_isolation(self):
        p=plan()
        self.assertEqual(p["suite_sha256"],fingerprint(holdout()))
        self.assertEqual([c["id"] for c in p["cases"]],["H01","H02","H03","H04"])
        self.assertEqual([c["arms"][0] for c in p["cases"]],["claims_v1","claims_v2"]*2)
        self.assertTrue(all("review" not in c for c in p["cases"]))
        self.assertTrue(PROMPT_V2.startswith(PROMPT))
        self.assertNotEqual(fingerprint(PROMPT),fingerprint(PROMPT_V2))
    def test_default_and_nested_selector_effects(self):
        c=plan()["cases"][0]
        raw=encode({"edits":[added(c["claims"][0],"XLSX",{"report_type":"reconciliation"})]})
        status,after,_=_claims(raw,c,1)
        self.assertEqual(status,"preview");self.assertEqual(after[0],c["claims"][0])
        self.assertEqual(select_records(after,topics=["reports"],at=AT)["claims"][0]["record"],"s1")
        self.assertEqual(select_records(after,topics=["reports"],at=AT,context={"report_type":"reconciliation"})["claims"][0]["text"],"XLSX")
        c=plan()["cases"][1]
        raw=encode({"edits":[added(c["claims"][0],"公制",{"audience":"us_customer","document":"maintenance_manual"})]})
        _,after,_=_claims(raw,c,1)
        self.assertEqual(after[:2],c["claims"])
        def pick(ctx):
            r=select_records(after,topics=["documentation"],at=AT,context=ctx)
            self.assertFalse(r["conflicts"]);self.assertEqual(r["omitted"],0)
            return r["claims"][0]["record"]
        self.assertEqual(pick({}),"s1")
        self.assertEqual(pick({"document":"maintenance_manual"}),"s1")
        self.assertEqual(pick({"audience":"us_customer"}),"s2")
        self.assertEqual(pick({"audience":"us_customer","document":"maintenance_manual"}),"p.1")
    def test_report_qualifiers_preserved_not_semantically_auto_scored(self):
        c=plan()["cases"][2]
        claim={"key":"resin-heat","topic":"materials",
               "text":"同事转述供应商称这批树脂耐受120摄氏度，未实测且未见检测报告。",
               "epistemic":"reported","conditions":{},"from":AT,"until":None}
        status,after,_=_claims(encode({"edits":[{"op":"add","claim":claim}]}),c,1)
        self.assertEqual(status,"preview");self.assertEqual(after[0]["text"],claim["text"])
        self.assertEqual(after[0]["epistemic"],"reported")
        # A valid label alone cannot certify semantic correctness.
        claim["text"]="这批树脂耐受120摄氏度"
        self.assertEqual(_claims(encode({"edits":[{"op":"add","claim":claim}]}),c,1)[0],"preview")
    async def test_actual_pair_payloads_differ_only_system_prompt(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"run";m=Mock()
            rows=await run(root,m,run_id="mock-only",allow_model_calls=True)
            self.assertEqual(len(rows),8);self.assertEqual(len(m.calls),8)
            for i,c in enumerate(plan()["cases"]):
                a,b=m.calls[2*i:2*i+2]
                self.assertEqual(a[1:],b[1:])
                self.assertEqual({a[0]["content"],b[0]["content"]},{PROMPT,PROMPT_V2})
                self.assertEqual(set(json.loads(a[1]["content"])),{"at","observation","claims"})
                for arm in c["arms"]:
                    folder=root/(c["id"]+"-"+arm)
                    with sqlite3.connect(folder/"pilot.sqlite3") as db:
                        self.assertEqual(db.execute("select status from model_calls").fetchall(),[("done",)])
                        self.assertEqual(db.execute("select count(*) from revisions where revision>1").fetchone(),(0,))
            self.assertTrue(all(r["semantic_quality"]=="unknown" and r["applied"] is False for r in rows))
            with self.assertRaises(FileExistsError):await run(root,m,run_id="mock-only",allow_model_calls=True)
            self.assertEqual(len(m.calls),8)
    async def test_allowance_and_uncertain_stop(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"run";m=Mock(fail=2)
            with self.assertRaises(PermissionError):await run(root,m,run_id="mock")
            self.assertFalse(root.exists())
            rows=await run(root,m,run_id="mock",allow_model_calls=True)
            self.assertEqual(len(rows),2)
            self.assertEqual(rows[-1]["status"],"transport_uncertain")
            self.assertEqual(json.loads((root/"result.json").read_text())["unattempted"],6)
            self.assertEqual(len(m.calls),2)

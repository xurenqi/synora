import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from evals.claim_scope_pilot import plan,run
from evals.claim_prompt_holdout import AT
from synora.claim_proposal_v4 import decode,preview,PROMPT_V4
from synora.claim_proposal import PROMPT_V2
from synora.store import Conflict,encode
from synora.runtime import Reply

def add(key="detail",topic="tutorials",conditions=None):
    return {"op":"add","claim":{"key":key,"topic":topic,"text":"先概述，再按需展开",
        "epistemic":"stated","conditions":{} if conditions is None else conditions,"from":AT,"until":None}}
def group(scope,*edits):return {"scope":scope,"edits":list(edits)}
def raw(*groups):return encode({"decisions":list(groups)})

class Mock:
    name="mock";model="fixture";max_tokens=512;structured=False
    def __init__(self,fail=None):self.calls=[];self.fail=fail
    async def complete(self,messages):
        self.calls.append(deepcopy(messages))
        if len(self.calls)==self.fail:raise TimeoutError("fixture")
        text=raw(group("current_turn")) if messages[0]["content"]==PROMPT_V4 else '{"no_change":true}'
        return Reply(text,{"prompt_tokens":100,"completion_tokens":10,"total_tokens":110})

class V4Tests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.c=plan()["cases"][0]
    def test_mixed_observation_only_durable_changes_preview(self):
        before=deepcopy(self.c["claims"])
        d=raw(group("durable",{"op":"close","record":"s1","at":AT},add()),
              group("redundant"),group("current_turn"))
        status,after,proposal=preview(d,self.c,7)
        self.assertEqual(status,"preview")
        self.assertEqual(after[0]["until"],AT)
        self.assertEqual(after[1],before[1])
        self.assertEqual(len(after),3)
        self.assertEqual(after[2]["observation_event"],7)
        self.assertEqual(after[2]["origin"],"unreviewed_synthetic_proposal")
        self.assertEqual(len(proposal["decisions"]),3)
        self.assertEqual(self.c["claims"],before)
    def test_non_durable_edits_rejected_atomically(self):
        before=deepcopy(self.c["claims"])
        for scope in ("current_turn","redundant","excluded","uncertain"):
            with self.assertRaises(Conflict):
                preview(raw(group("durable",{"op":"close","record":"s1","at":AT},add()),group(scope,add("x"))),self.c,7)
        self.assertEqual(self.c["claims"],before)
    def test_exact_shapes_and_no_text_in_non_durable(self):
        for p in ('{"no_change":true}','{"decisions":[]}',
                  '{"decisions":[{"scope":"excluded","edits":[],"text":"secret"}]}',
                  '{"decisions":[{"scope":"unknown","edits":[]}]}',
                  '{"decisions":[{"scope":"durable","edits":[]}]}',
                  '{"decisions":[{"scope":"durable","scope":"current_turn","edits":[]}]}',
                  raw(*[group("current_turn") for _ in range(9)]),
                  raw(group("durable",*[add("x"+str(i)) for i in range(5)]),group("durable",*[add("y"+str(i)) for i in range(4)]))):
            with self.subTest(p=p[:100]),self.assertRaises(ValueError):
                decode(p,observed_at=AT,records=self.c["claims"])
    def test_condition_type_not_coerced(self):
        for conditions in ([],{"load":80},{"load":True},{"load":"80"},{"load":"high load"}):
            with self.assertRaises(ValueError):
                decode(raw(group("durable",add("x",conditions=conditions))),observed_at=AT,records=self.c["claims"])
    def test_global_closure_validation_across_groups(self):
        close={"op":"close","record":"s1","at":AT}
        with self.assertRaises(Conflict):
            decode(raw(group("durable",close),group("durable",close)),observed_at=AT,records=self.c["claims"])
        with self.assertRaises(Conflict):
            decode(raw(group("durable",{"op":"close","record":"not-supplied","at":AT})),observed_at=AT,records=self.c["claims"])
    def test_non_durable_no_change(self):
        status,after,p=preview(raw(group("excluded"),group("current_turn"),group("uncertain")),self.c,7)
        self.assertEqual(status,"no_change")
        self.assertEqual(after,self.c["claims"])
        self.assertEqual(p["proposal"],{"no_change":True})
    def test_semantic_mislabel_not_certified(self):
        # A schema-valid model assertion of durability can still be false.
        status,after,p=preview(raw(group("durable",add("oneoff"))),self.c,7)
        self.assertEqual(status,"preview")
        self.assertEqual(after[-1]["origin"],"unreviewed_synthetic_proposal")
    async def test_runner_same_inputs_no_replay(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"run";m=Mock()
            rows=await run(root,m,run_id="fixture",allow_model_calls=True)
            self.assertEqual(len(rows),6)
            for i in range(3):
                a,b=m.calls[i*2:i*2+2]
                self.assertEqual(a[1:],b[1:])
                self.assertEqual({a[0]["content"],b[0]["content"]},{PROMPT_V2,PROMPT_V4})
                self.assertEqual(set(json.loads(a[1]["content"])),{"at","observation","claims"})
            for row in rows:
                self.assertEqual(row["status"],"no_change")
                self.assertFalse(row["applied"])
                self.assertEqual(row["semantic_quality"],"unknown")
                if row["arm"]=="claims_v4":self.assertEqual(row["proposal"]["decisions"],[group("current_turn")])
            with self.assertRaises(FileExistsError):await run(root,m,run_id="fixture",allow_model_calls=True)
            self.assertEqual(len(m.calls),6)
    async def test_uncertainty_stops(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"run";m=Mock(fail=2)
            rows=await run(root,m,run_id="fixture",allow_model_calls=True)
            self.assertEqual(len(rows),2)
            self.assertEqual(rows[-1]["status"],"transport_uncertain")
            self.assertEqual(json.loads((root/"result.json").read_text())["unattempted"],4)

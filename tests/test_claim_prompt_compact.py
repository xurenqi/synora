import json
import unittest
import tempfile
from pathlib import Path
from copy import deepcopy
from evals.claim_prompt_compact import plan,run,cases
from evals.cognition_review import fingerprint
from synora.claim_proposal import PROMPT_V2,PROMPT_V3
from synora.runtime import Reply

class Mock:
    name="mock";model="fixture";max_tokens=512;structured=False
    def __init__(self,fail=None):self.calls=[];self.fail=fail
    async def complete(self,messages):
        self.calls.append(deepcopy(messages))
        if len(self.calls)==self.fail:raise TimeoutError("fixture")
        return Reply('{"no_change":true}',{"prompt_tokens":100,"completion_tokens":6,"total_tokens":106})

class CompactTests(unittest.IsolatedAsyncioTestCase):
    def test_plan_and_compactness(self):
        p=plan()
        self.assertEqual(p["suite_sha256"],fingerprint(cases()))
        self.assertEqual(p["max_calls"],6)
        self.assertTrue(all("review" not in c for c in p["cases"]))
        self.assertLess(len(PROMPT_V3.encode()),len(PROMPT_V2.encode()))
    async def test_same_inputs_and_fixed_budget(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"run";m=Mock()
            rows=await run(root,m,run_id="fixture",allow_model_calls=True)
            self.assertEqual(len(rows),6)
            for i,c in enumerate(plan()["cases"]):
                a,b=m.calls[2*i:2*i+2]
                self.assertEqual(a[1:],b[1:])
                self.assertEqual({a[0]["content"],b[0]["content"]},{PROMPT_V2,PROMPT_V3})
                self.assertEqual(set(json.loads(a[1]["content"])),{"at","observation","claims"})
            self.assertTrue(all(r["applied"] is False and r["semantic_quality"]=="unknown" for r in rows))
            with self.assertRaises(FileExistsError):await run(root,m,run_id="fixture",allow_model_calls=True)
            self.assertEqual(len(m.calls),6)
    async def test_uncertain_stop(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"run";m=Mock(fail=2)
            rows=await run(root,m,run_id="fixture",allow_model_calls=True)
            self.assertEqual(len(rows),2)
            self.assertEqual(rows[-1]["status"],"transport_uncertain")
            self.assertEqual(json.loads((root/"result.json").read_text())["unattempted"],4)

"""Regression for the role-client event-loop boundary, synthetic only."""
import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from evals.context_request_trial import Provider,score
from synora.claim_proposal import _digest
from synora.claim_native_probe import _save
from evals.context_request_trial import cases

class RoleClientLoopTests(unittest.IsolatedAsyncioTestCase):
    async def test_sync_client_owns_event_loop(self):
        calls=[]
        async def inner():
            return {"choices":[{"finish_reason":"stop","message":{"content":"fixture"}}],
                    "usage":{"prompt_tokens":10,"completion_tokens":2,"total_tokens":12}}
        def client(payload):
            calls.append(payload)
            return asyncio.run(inner())
        p=Provider(client,Path("/nonexistent/synthetic-grant"))
        # Mock only the permission predicate and transport in this unit test.
        with patch("evals.context_request_trial.grant_active",return_value=True):
            r=await p.complete([{"role":"user","content":"synthetic"}])
        self.assertEqual(r.text,"fixture")
        self.assertEqual(len(calls),1)
        self.assertEqual(p.count,1)
    async def test_denied_grant_and_transport_failure_no_retry(self):
        calls=[]
        def client(payload):
            calls.append(payload)
            raise TimeoutError("synthetic")
        p=Provider(client,Path("/nonexistent/synthetic-grant"))
        with patch("evals.context_request_trial.grant_active",return_value=False):
            with self.assertRaises(PermissionError):await p.complete([])
        self.assertEqual(calls,[])
        with patch("evals.context_request_trial.grant_active",return_value=True):
            with self.assertRaises(TimeoutError):await p.complete([])
        self.assertEqual(len(calls),1)
        self.assertEqual(p.count,1)
    def test_uncertain_usage_is_not_zero_cost(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);refs=cases();p={"synthetic":True};pd=_digest(p);rd=_digest(refs)
            _save(root/"plan.json",p);_save(root/"references.json",refs)
            _save(root/"batch-result.json",{"plan":pd,"rows":[{"id":"C01","status":"uncertain","calls":1}],"calls":1,"state_unchanged":True})
            _save(root/"C01-result.json",{"id":"C01","status":"uncertain","calls":1,"applied":False})
            score(root,pd,rd)
            import json
            result=json.loads((root/"score.json").read_text())
            self.assertFalse(result["usage_complete"])
            self.assertEqual(result["calls"],1)
            self.assertEqual(len(result["rows"]),1)
if __name__=="__main__":unittest.main()

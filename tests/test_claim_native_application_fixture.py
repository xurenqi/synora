"""Stage-boundary tests for the offline-only native acceptance fixture."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from evals.claim_native_application_fixture import MODE,prepare,mock,review,apply,verify
from synora.store import Conflict

class NativeFixtureTests(unittest.TestCase):
    def test_independent_process_stages_and_exact_replay(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"fixture"
            def run(stage,*args):
                p=subprocess.run([sys.executable,"-B","-m","evals.claim_native_application_fixture",
                                  stage,str(root),*args],capture_output=True,text=True,check=True)
                r=json.loads(p.stdout);self.assertEqual(r["mode"],MODE);return r
            self.assertEqual(run("prepare")["revision"],2)
            a=run("mock");self.assertEqual(a["mock_transport_calls"],1);self.assertFalse(a["applied"])
            b=run("mock");self.assertEqual(b["mock_transport_calls"],0);self.assertEqual(b["status"],"cached")
            v=run("review");self.assertEqual(v["status"],"pending_explicit_fixture_approval")
            self.assertEqual(run("apply",v["review_digest"])["revision"],3)
            self.assertEqual(run("apply",v["review_digest"])["revision"],3)
            out=run("verify")
            self.assertEqual(out["provider_calls"],0);self.assertEqual(out["mock_calls"],1)
            self.assertEqual(out["missing_condition"],"blocked")
            self.assertEqual(out["integrity"],"ok")
    def test_stage_boundaries_and_wrong_approval(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/"fixture";prepare(root)
            with self.assertRaises(Conflict):review(root)
            with self.assertRaises(FileExistsError):prepare(root)
            mock(root)
            v=review(root)
            with self.assertRaises(Conflict):apply(root,"wrong")
            self.assertFalse((root/"applied.json").exists())
            self.assertEqual(review(root)["review_digest"],v["review_digest"])
            apply(root,v["review_digest"])
            self.assertEqual(verify(root)["revision"],3)
            with self.assertRaises(Conflict):apply(root,"different")

"""Cross-session MA leads with the frozen encoder; no remote models."""
import json
import os
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch
from rebuild import ace, ma_unified, ma_advisor, observe
from rebuild.chat import Chat
from rebuild.test_ace_dispatch import Recorder
from rebuild import cognitive_prompts as cp

@unittest.skipUnless(os.getenv("SYNORA_MA_MODEL_CACHE"),"requires frozen BGE")
class TentativeLeadTests(unittest.TestCase):
    def test_cross_session_selector(self):
        with tempfile.TemporaryDirectory() as root:
            log=[]
            ds=Recorder("DeepSeek",["记住了，你喜欢橘子。","你喜欢橘子。"],log)
            q=Recorder("Qwen",[],log)
            chat=Chat(root,[ds,q],independent_environment=True,
                      ma_shadow=True,ma_consume=True,ma_persist=True)
            owner="a"
            cp.set_role(chat.store,owner,q.name,chat.runtime.providers)
            ace.save_settings(chat.store,owner,"manual","A",False)
            first=uuid.uuid4().hex
            s1=chat.create(owner)
            self.assertEqual(chat.send(owner,s1,first,ds.name,"我喜欢橘子。")["state"],"done")
            s2=chat.create(owner)
            ace.save_settings(chat.store,owner,"auto",None,True)
            prompt="我喜欢什么水果？"
            req=uuid.uuid4().hex
            with chat.store.transaction(write=False) as db:
                snapshot=ma_unified.prepare(db,owner,req,prompt,time.time(),[],False)
            proposal=ma_unified.propose(snapshot,owner,req,prompt,{"route":"A","mode":"auto","kind":"direct"},time.time(),[])
            self.assertTrue(proposal["candidates"])
            self.assertFalse(proposal["diagnostics"]["gate_accepted"])
            self.assertTrue(proposal["diagnostics"]["review_required"])
            self.assertFalse(proposal["diagnostics"]["semantic_context_eligible"])
            q.outputs.append(json.dumps({"context":"","need":"","evidence":[{"source":"ma:"+first+":user","quote":"我喜欢橘子。"}]},ensure_ascii=False))
            result=chat.send(owner,s2,req,ds.name,prompt)
            self.assertEqual(result["state"],"done")
            snap=observe.snapshot(chat,owner,s2,req)
            self.assertEqual(snap["ace_dispatch"]["route"],"B")
            self.assertEqual(log,["DeepSeek","Qwen","DeepSeek"])
            self.assertIn("我喜欢橘子。","\n".join(m["content"] for m in q.requests[0]))
            self.assertIn("我喜欢橘子。","\n".join(m["content"] for m in ds.requests[-1]))
            self.assertIn("historical_dialogue_not_verified_fact","\n".join(m["content"] for m in ds.requests[-1]))
            with chat.store.transaction(write=False) as db:
                with self.assertRaises(PermissionError):
                    ma_advisor.previews(db,"different",req,proposal)
            print("fruit_fixture",proposal["reason"],proposal["diagnostics"]["gate_probability"],proposal["diagnostics"]["candidate_similarity"],"route",snap["ace_dispatch"]["route"])
    def test_empty_and_visible(self):
        now=time.time()
        row={"id":"a"*32+":user","text":"我喜欢橘子。","parent":"","day":now/86400}
        route={"route":"A","mode":"auto","kind":"direct"}
        for rows,visible in (([],[]),([row],["a"*32])):
            p=ma_unified.propose((rows,set(),{},{}),"a","b"*32,"我喜欢什么水果？",route,now,visible)
            self.assertFalse(p["candidates"])

if __name__=="__main__":
    unittest.main()

import json
from rebuild.test_ace_dispatch import cognitive_evidence
import tempfile
import unittest
from rebuild.chat import Chat
from rebuild import ace,cognition
from rebuild.test_ace_dispatch import Recorder,tid

class PreflightCompatTests(unittest.TestCase):
    def test_nested_need_and_partial_fields(self):
        p=cognition.preflight_packet({"context":"已有部分历史","need":"<认知需求>查询最早一句</认知需求>","ace_route":"B"})
        self.assertEqual(p["need"],"查询最早一句")
        self.assertEqual(p["context"],"已有部分历史")
        self.assertEqual(cognition.preflight_packet({"context":None,"need":"查询历史"})["need"],"查询历史")
        self.assertEqual(cognition.preflight_packet({"context":"资料","need":None})["context"],"资料")
        self.assertEqual(len(cognition.preflight_packet({"context":"字"*1200,"need":"字"*700})["need"]),600)
        self.assertIsNone(cognition.preflight_packet({}))
        p=cognition.preflight_packet({"history_lookup":{"order":"oldest","role":"user","query":""}})
        self.assertIn("history_lookup",p)
        p=cognition.preflight_packet({"context":"资料","history_lookup":{"order":"bad"}})
        self.assertTrue(p["lookup_unavailable"])

    def test_text_need_can_select_existing_local_history(self):
        with tempfile.TemporaryDirectory() as root:
            log=[]
            ds=Recorder("DeepSeek",["答复","第一条是你好"],log)
            q=Recorder("Qwen",['{"context":"","need":"<认知需求>查最早的原话</认知需求>"}',
                '{"allow":true,"tool":"session_history","args":{"order":"oldest","role":"user","query":""}}'],log)
            chat=Chat(root,[ds,q],independent_environment=True)
            owner="a";s=chat.create(owner);ace.save_settings(chat.store,owner,"manual","A",False)
            chat.send(owner,s,tid(),ds.name,"你好")
            ace.save_settings(chat.store,owner,"manual","B",False)
            self.assertEqual(chat.send(owner,s,tid(),ds.name,"第一句是什么")["answer"],"第一条是你好")
            self.assertEqual(log,["DeepSeek","Qwen","Qwen","DeepSeek"])
            plan=json.loads(q.requests[1][-1]["content"])
            self.assertEqual(plan["my_need"],"查最早的原话")
            data=json.loads(cognitive_evidence(ds.requests[-1]).split("\n",1)[1])
            self.assertEqual(json.loads(data["lookup"])["matches"][0]["user"]["text"],"你好")

    def test_failed_preflight_keeps_evidence_status_without_retry(self):
        with tempfile.TemporaryDirectory() as root:
            log=[];ds=Recorder("DeepSeek",["尚未确认"],log);q=Recorder("Qwen",["not JSON"],log)
            chat=Chat(root,[ds,q],independent_environment=True)
            owner="a";s=chat.create(owner);ace.save_settings(chat.store,owner,"manual","B",False)
            self.assertEqual(chat.send(owner,s,tid(),ds.name,"最初说了什么")["answer"],"尚未确认")
            self.assertEqual(log,["Qwen","DeepSeek"])
            data=json.loads(cognitive_evidence(ds.requests[-1]).split("\n",1)[1])
            self.assertEqual(data["lookup"],cognition.FAIL)
            self.assertIn("不能把当前可见窗口当作完整历史",data["evidence_status"])

if __name__=="__main__":
    unittest.main()

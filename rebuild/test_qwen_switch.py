"""Shared prefix and final task selector regression using synthetic model calls."""
import json
import tempfile
import unittest
from rebuild import cognition, cognitive_prompts as cp, ace
from rebuild.chat import Chat
from rebuild.test_ace_dispatch import Recorder, tid

class SwitchTests(unittest.TestCase):
    def test_shared_prefix_and_task_last(self):
        requests=[]
        for slot,task in cognition.SWITCH_TASKS.items():
            original=cognition._messages(cognition._switch_base(None,task),
                      {"user_message":"synthetic","recent_context":[{"task":"feedback"}]})
            wrapped=cognition.switch_messages("Qwen",slot,original)
            requests.append(wrapped)
            data=json.loads(wrapped[1]["content"])
            self.assertEqual(list(data)[-1],"task")
            self.assertEqual(data.pop("task"),task)
            self.assertEqual(data,json.loads(original[1]["content"]))
            self.assertEqual(cognition.switch_messages("DeepSeek",slot,original),original)
        self.assertEqual(len({r[0]["content"] for r in requests}),1)
        self.assertGreater(len(requests[0][0]["content"]),2900)
        self.assertIn("其他 CASE 的要求",requests[0][0]["content"])

    def test_active_override_and_permission_suffix_preserved(self):
        prompts={"preflight":{"body":"管理员自定义规则"},
                 "review":{"body":"不应发送的其他任务自定义内容"}}
        raw,suffix=cognition._preflight_messages(prompts,"测试",[],{}, {},ma_lookup_available=True)
        wrapped=cognition.switch_messages("Qwen","rebuild-cognition-preflight",raw,prompts)
        self.assertIn("管理员自定义规则",wrapped[0]["content"])
        self.assertNotIn("不应发送的其他任务自定义内容",wrapped[0]["content"])
        self.assertTrue(json.loads(wrapped[1]["content"])["known_context"]["ma_lookup_available"])
        self.assertNotIn("公开联网已获本轮用户许可",wrapped[0]["content"])
        self.assertEqual(suffix,"")
        raw[0]["content"]+="\n仅本轮真实允许的公开查询能力"
        wrapped=cognition.switch_messages("Qwen","rebuild-cognition-preflight",raw,prompts)
        self.assertIn("仅本轮真实允许的公开查询能力",wrapped[0]["content"])
        self.assertEqual(list(json.loads(wrapped[1]["content"]))[-1],"task")

    def test_unrecognized_legacy_request_not_changed(self):
        m=[{"role":"system","content":"unknown"},{"role":"user","content":"{}"}]
        self.assertIs(cognition.switch_messages("Qwen","rebuild-cognition-plan",m),m)

    def test_real_chat_b_plan_review_feedback(self):
        looked=[]
        async def lookup(args):
            looked.append(args)
            return {"value":"example"}
        with tempfile.TemporaryDirectory() as root:
            log=[]
            ds=Recorder("DeepSeek",["我找到资料了。"],log)
            q=Recorder("Qwen",[
                '{"context":"","need":"查资料","ace_route":"B"}',
                '{"allow":true,"tool":"lookup","args":{},"ace_route":"B"}',
                '{"usable":true,"fields":[["value"]],"ace_route":"B"}',
                '{"note":"无新增长期事实","chat_context":""}'
            ],log)
            chat=Chat(root,[ds,q],independent_environment=True,
                      cognitive_tools={"lookup":("只读查找",lookup)})
            owner="test-owner"
            session=chat.create(owner)
            ace.save_settings(chat.store,owner,"manual","B",False)
            turn=tid()
            result=chat.send(owner,session,turn,"DeepSeek","查资料")
            self.assertEqual(result["state"],"done")
            self.assertEqual(looked,[{}])
            self.assertIn("example",ds.requests[0][-2]["content"])
            result2=chat.reflect(owner,session,turn,"Qwen")
            self.assertEqual(result2["state"],"done")
            self.assertEqual(log,["Qwen","Qwen","Qwen","DeepSeek","Qwen"])
            self.assertEqual([json.loads(r[-1]["content"])["task"] for r in q.requests],
                             ["preflight","plan","review","feedback"])
            prefix=q.requests[0][0]["content"].split("\n仅对本轮所选 CASE 生效的补充规则：\n")[0]
            for request in q.requests:
                self.assertTrue(request[0]["content"].startswith(prefix))
                self.assertEqual(list(json.loads(request[-1]["content"]))[-1],"task")
            self.assertNotIn('"task":"',ds.requests[0][-1]["content"])

if __name__=="__main__":
    unittest.main()

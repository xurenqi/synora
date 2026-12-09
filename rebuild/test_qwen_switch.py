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
            self.assertEqual(data.pop("task_runtime"),{"enabled":[]})
            self.assertEqual(data,json.loads(original[1]["content"]))
            self.assertEqual(cognition.switch_messages("DeepSeek",slot,original),original)
        self.assertEqual(len({r[0]["content"] for r in requests}),1)
        self.assertEqual(len(cognition.SWITCH_TASKS),9)
        self.assertEqual(len(set(cognition.SWITCH_TASKS.values())),7)
        self.assertIn("统一认知协议 v2",requests[0][0]["content"])
        self.assertIn("其他 CASE 的要求",requests[0][0]["content"])

    def test_active_override_and_permission_suffix_preserved(self):
        prompts={"preflight":{"body":"管理员自定义规则"},
                 "review":{"body":"不应发送的其他任务自定义内容"}}
        raw,suffix=cognition._preflight_messages(prompts,"测试",[],{}, {},ma_lookup_available=True)
        wrapped=cognition.switch_messages("Qwen","rebuild-cognition-preflight",raw,prompts)
        data=json.loads(wrapped[1]["content"])
        self.assertEqual(wrapped[0]["content"],cognition._switch_system())
        self.assertEqual(data["task_runtime"]["overrides"],{"preflight":"管理员自定义规则"})
        self.assertNotIn("不应发送的其他任务自定义内容",wrapped[1]["content"])
        self.assertTrue(data["known_context"]["ma_lookup_available"])
        self.assertNotIn("web_search",data["task_runtime"]["enabled"])
        self.assertEqual(suffix,"")
        tools={cognition.web.TOOL:("本轮许可的公开搜索工具说明",None)}
        raw,suffix=cognition._preflight_messages(prompts,"测试",[],{},tools)
        raw[0]["content"]+=suffix
        online=cognition.switch_messages("Qwen","rebuild-cognition-preflight",raw,prompts,tools=tools)
        self.assertEqual(online[0]["content"],wrapped[0]["content"])
        data=json.loads(online[1]["content"])
        self.assertIn("web_search",data["task_runtime"]["enabled"])
        self.assertEqual(data["task_runtime"]["web_search"],"本轮许可的公开搜索工具说明")
        self.assertEqual(list(data)[-1],"task")
        raw[0]["content"]+="\n意外的调用者规则"
        self.assertIs(cognition.switch_messages("Qwen","rebuild-cognition-preflight",raw,prompts,tools=tools),raw)

    def test_feedback_and_judge_conditional_rules(self):
        from rebuild import feedback
        routes={"A":{"name":"A","steps":["dialogue"]}}
        prompts={"selection":{"body":"自定义选择"},"promotion":{"body":"自定义晋升"}}
        body=cognition._switch_base(prompts,"feedback")+cp.text(prompts,"selection")+cp.text(prompts,"promotion")+cp.REVISIONS+ace.TEACHING_PROTOCOL+feedback.MA_REVIEW_INSTRUCTION
        raw=cognition._messages(body,{"observation":{"user":"synthetic"},"ace_routes":routes})
        m=cognition.switch_messages("Qwen","rebuild-feedback",raw,prompts,feedback_selection=True,feedback_teaching=True,feedback_ma=True)
        self.assertEqual(m[0]["content"],cognition._switch_system())
        self.assertEqual(json.loads(m[1]["content"])["task_runtime"],{"overrides":{"selection":"自定义选择","promotion":"自定义晋升"},"enabled":["feedback_selection","feedback_teaching","feedback_ma"]})
        raw=cognition._messages(cognition._switch_base(None,"judge")+cognition.MA_EVIDENCE_INSTRUCTION+ace.call_teaching_prompt(routes),{"my_draft":"synthetic"})
        m=cognition.switch_messages("Qwen","rebuild-cognition-judge",raw,options=routes,judge_ma=True)
        self.assertEqual(m[0]["content"],cognition._switch_system())
        self.assertEqual(json.loads(m[1]["content"])["task_runtime"],{"ace_routes":routes,"enabled":["judge_ma","ace_teaching"]})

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
            prefix=cognition._switch_system()
            for request in q.requests:
                self.assertEqual(request[0]["content"],prefix)
                self.assertEqual(list(json.loads(request[-1]["content"]))[-1],"task")
            self.assertNotIn('"task":"',ds.requests[0][-1]["content"])

if __name__=="__main__":
    unittest.main()

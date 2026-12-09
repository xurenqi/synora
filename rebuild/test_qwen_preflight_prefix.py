"""B request prefix regression; no remote provider calls or cache estimates."""
import datetime
import json
import unittest
from unittest.mock import patch

from rebuild import cognition, cognitive_prompts as cp
from rebuild import test_ace_dispatch


class PreflightPrefixTests(unittest.TestCase):
    def setUp(self):
        self.messages=[{"role":"system","content":"固定角色背景"},
                       {"role":"user","content":"之前的对话"},
                       {"role":"user","content":"我喜欢什么水果？"}]
        self.known={"history_scope":{"visible_turns":1},
                    "reference_notes":"参考原文", "long_term":[{"body":"长期记忆"}],
                    "selected":None,"recall":None}
        self.candidates=[{"source":"ma:fixture:user","role":"user",
                          "quote":"我喜欢橘子。","confidence":"tentative"}]

    def build(self, known=None, tools=None, prompt=None, prompts=None):
        return cognition._preflight_messages(
            prompts,prompt or self.messages[-1]["content"],self.messages,
            self.known if known is None else known,tools or {})

    def test_same_system_prefix_with_or_without_ma(self):
        base,s1=self.build()
        known={**self.known,"ma_candidates":self.candidates}
        enhanced,s2=self.build(known,prompt="我还喜欢什么？")
        self.assertEqual(base[0],enhanced[0])
        self.assertEqual(s1,s2)
        self.assertEqual(s1,"")
        raw=json.loads(enhanced[1]["content"])
        self.assertEqual(raw["known_context"],known)
        self.assertEqual(raw["recent_context"],self.messages[:-1])
        self.assertEqual(raw["user_message"],"我还喜欢什么？")
        self.assertEqual(list(raw["known_context"]),["reference_notes","long_term","history_scope","selected","recall","ma_candidates"])
        self.assertEqual(list(raw)[-1],"user_message")
        self.assertIn("旧提问本身不能证明答案",base[0]["content"])
        self.assertIn("跨会话事实",base[0]["content"])

    def test_date_moves_out_of_system_and_web_is_conditional(self):
        tools={cognition.web.TOOL:("允许的测试查询说明",None)}
        with patch.object(cognition.web.search_convergence,"calendar_date",
                          return_value=datetime.date(2026,12,9)):
            first,s1=self.build(tools=tools)
        with patch.object(cognition.web.search_convergence,"calendar_date",
                          return_value=datetime.date(2026,12,10)):
            second,s2=self.build(tools=tools)
        offline,s3=self.build()
        self.assertEqual(first[0],second[0])
        self.assertEqual(first[0],offline[0])
        self.assertEqual(s1,s2)
        self.assertEqual(s3,"")
        self.assertNotIn("2026-12-09",s1)
        self.assertEqual(json.loads(first[1]["content"])["known_context"]["current_search_date"],"2026-12-09")
        self.assertEqual(json.loads(second[1]["content"])["known_context"]["current_search_date"],"2026-12-10")
        self.assertNotIn("current_search_date",json.loads(offline[1]["content"])["known_context"])
        self.assertNotIn("公开联网已获",offline[0]["content"])
        self.assertIn("公开联网已获",s1)

    def test_managed_prompt_retained(self):
        messages,_=self.build(prompts={"preflight":{"body":"所有者自定义前置规则"}})
        self.assertTrue(messages[0]["content"].startswith(cp.TASK_PROTOCOL+"\n\n所有者自定义前置规则"))

    def test_actual_b_uses_same_two_model_calls(self):
        result,log,ds,q,snap=test_ace_dispatch.DispatchTests().run_route("B",["正常回复。"],
            ['{"context":"","need":"","evidence":[]}'])
        self.assertEqual(log,["cognition-model","dialogue-model"])
        self.assertEqual(q[0][0]["content"],cognition.COMPACT_PREFLIGHT+cognition.COMPACT_ACE)
        self.assertIn("仅有明确新增价值才选1条",q[0][0]["content"])
        self.assertIn("完整source及连续原话",q[0][0]["content"])
        self.assertIn("ACE教学",q[0][0]["content"])
        self.assertLess(q[0][0]["content"].index("known_context.ma_candidates"),q[0][0]["content"].index("ACE教学"))
        self.assertNotIn("公开联网已获",q[0][0]["content"])
        self.assertEqual(result,"正常回复。")


if __name__=="__main__":
    unittest.main()

"""Independent prompts and compact preflight regression using synthetic model calls."""
import json
import tempfile
import unittest
from rebuild import cognition, cognitive_prompts as cp, ace
from rebuild.chat import Chat
from rebuild.test_ace_dispatch import Recorder, tid

class SwitchTests(unittest.TestCase):
    def test_independent_tasks_and_stable_preflight(self):
        for slot,task in cognition.SWITCH_TASKS.items():
            original=cognition._messages(cognition._switch_base(None,task),
                      {"user_message":"synthetic","recent_context":[{"task":"feedback"}]})
            wrapped=cognition.switch_messages("Qwen",slot,original)
            self.assertEqual(cognition.switch_messages("DeepSeek",slot,original),original)
            if task!="preflight":
                self.assertIs(wrapped,original)
            else:
                self.assertEqual(wrapped[0]["content"],cognition.COMPACT_PREFLIGHT+cognition.COMPACT_ACE)
                data=json.loads(wrapped[1]["content"])
                self.assertEqual(data.pop("task_runtime"),{})
                self.assertEqual(data,json.loads(original[1]["content"]))
                self.assertLess(len(wrapped[0]["content"]),1000)
        self.assertEqual(len(cognition.SWITCH_TASKS),9)

    def test_digital_physical_world_boundary(self):
        from rebuild import feedback, layers
        rule = "数字世界状态不能证明物理世界现况；缺依据则按需查询或说明未知。"
        for task in ("preflight", "judge", "feedback", "plan", "review", "classify"):
            self.assertIn(rule, cp.text(None, task))
        raw, _ = cognition._preflight_messages(None, "物理世界气温", [], {}, {})
        request = cognition.switch_messages("Qwen", "rebuild-cognition-preflight", raw)
        self.assertIn(rule, request[0]["content"])
        self.assertLess(len(request[0]["content"]), 1000)
        self.assertIn(rule, layers.COGNITION_PROTOCOL)
        self.assertIn(rule, feedback.COMPACT_FEEDBACK_RULES)

    def test_independent_preflight_context_projection(self):
        from rebuild import layers, ace_memory_tasks as mt
        import copy
        for suffix in ("", mt.protocol(False), mt.protocol(True)):
            prefix={"role":"system","content":"自定义身份与关系\n\n"+layers.COGNITION_PROTOCOL+suffix}
            style={"role":"system","content":"我的身份背景：\nL1\n"+layers.DEFAULT_L1}
            custom={"role":"system","content":"我的基本认知：\nL0\n保留事实"}
            history=[{"role":"user","content":"我喜欢橘子"},{"role":"assistant","content":"知道了"},
                     {"role":"user","content":"数字世界温度：24度"}]
            candidate={"source":"ma:example","quote":"我喜欢橘子","role":"user","confidence":"tentative"}
            known={"reference_notes":"","selected":None,"recall":None,"long_term":[],
                   "history_scope":{"visible_turns":1,"complete_history":False},
                   "ma_candidates":[candidate],"ma_lookup_available":True}
            data={"recent_context":[prefix,style,custom,*history],"known_context":known,
                  "user_message":"你还记得吗"}
            before=copy.deepcopy(data)
            result=cognition._preflight_projection(data)
            self.assertEqual(data,before)
            self.assertEqual(result["recent_context"][0]["content"],"交流模型基础设定：自定义身份与关系")
            self.assertEqual(result["recent_context"][1:],[custom,*history])
            self.assertNotIn(style,result["recent_context"])
            self.assertEqual(result["known_context"],{k:known[k] for k in ("history_scope","ma_candidates","ma_lookup_available")})
            self.assertEqual(result["user_message"],data["user_message"])
            self.assertLess(len(json.dumps(result,ensure_ascii=False)),len(json.dumps(data,ensure_ascii=False)))
            raw,_=cognition._preflight_messages(None,data["user_message"],data["recent_context"]+[{"role":"user","content":data["user_message"]}],known,{})
            sent=cognition.switch_messages("Qwen","rebuild-cognition-preflight",raw)
            self.assertEqual(json.loads(sent[1]["content"])["recent_context"],result["recent_context"])
            self.assertIs(cognition.switch_messages("DeepSeek","rebuild-cognition-preflight",raw),raw)
        unknown={"recent_context":[{"role":"system","content":"自定义协议"}],"known_context":{"selected":None}}
        self.assertIs(cognition._preflight_projection(unknown),unknown)
        custom_l1={"role":"system","content":"我的身份背景：\nL1\n我与网友共同维护项目。"}
        data["recent_context"]=[prefix,custom_l1,*history]
        self.assertEqual(cognition._preflight_projection(data)["recent_context"][1],custom_l1)
        mixed={"role":"system","content":"我的身份背景：\nL1\n我与网友共同维护项目。\n\n"+layers.DEFAULT_L1}
        data["recent_context"]=[prefix,mixed,*history]
        self.assertEqual(cognition._preflight_projection(data)["recent_context"][1],custom_l1)
        self.assertIn(mixed,data["recent_context"])

    def test_preflight_deduplicates_only_exact_visible_memories(self):
        from rebuild import layers, longterm
        import copy
        prefix={"role":"system","content":"基础设定\n\n"+layers.COGNITION_PROTOCOL}
        durable=[{"id":"a"*32,"body":"用户偏好橘子","revision":2,"source_turn":"b"*32}]
        selected={"body":"我喜欢猫","created":123,"source":"fixture"}
        known={"long_term":durable,"selected":selected,"reference_notes":"独立参考资料",
               "history_scope":{"visible_turns":1,"complete_history":False}}
        visible=[longterm.message(durable),layers.selection_message(selected),
                 {"role":"user","content":"你好"},{"role":"assistant","content":"你好"}]
        data={"recent_context":[prefix,*visible],"known_context":known,"user_message":"还记得吗"}
        original=copy.deepcopy(data)
        result=cognition._preflight_projection(data)
        self.assertEqual(data,original)
        self.assertEqual(result["recent_context"][1:],visible)
        self.assertNotIn("long_term",result["known_context"])
        self.assertNotIn("selected",result["known_context"])
        self.assertEqual(result["known_context"]["reference_notes"],"独立参考资料")
        self.assertLess(len(json.dumps(result,ensure_ascii=False)),len(json.dumps(data,ensure_ascii=False)))
        data["recent_context"]=[prefix,*visible[2:]]
        expected={**known,"long_term":[{"body":durable[0]["body"]}]}
        self.assertEqual(cognition._preflight_projection(data)["known_context"],expected)
        data["recent_context"]=[prefix,longterm.message([{**durable[0],"body":"用户偏好苹果"}]),*visible[2:]]
        self.assertEqual(cognition._preflight_projection(data)["known_context"],expected)

    def test_preflight_auxiliary_uses_task_scope_and_compact_evidence(self):
        from rebuild import layers, longterm
        import copy
        prefix={"role":"system","content":"基础设定\n\n"+layers.COGNITION_PROTOCOL}
        durable=[{"id":"a"*32,"body":"用户偏好橘子","revision":2,"source_turn":"b"*32}]
        selected={"body":"我喜欢猫","turn":"c"*32}
        def item(source,content):
            return {"source":source,"content":content}
        note=item("previous_cognition","先前推测，非事实")
        old_memory=item("long_term_memory",longterm.message(durable)["content"])
        old_selected=item("historical_user_quote",layers.selection_message(selected)["content"])
        quote=item("quoted_history","独立引用原文")
        other=item("background_data","独立背景事实")
        mismatched=item("long_term_memory","不同版本的记忆")
        extension={**note,"new_field":"未知扩展"}
        user={"role":"user","content":"先前推测，非事实"}
        known={"long_term":durable,"selected":selected,"reference_notes":"独立参考资料"}
        data={"recent_context":[prefix,user],"known_context":known,
              "auxiliary_context":[note,old_memory,old_selected,quote,other,mismatched,extension],"user_message":"还记得吗"}
        original=copy.deepcopy(data)
        result=cognition._preflight_projection(data)
        self.assertEqual(data,original)
        self.assertEqual(result["recent_context"][1:],[user])
        self.assertEqual(result["auxiliary_context"],[quote,other,mismatched,extension])
        self.assertEqual(result["known_context"],{"long_term":[{"body":"用户偏好橘子"}],
            "selected":{"body":"我喜欢猫"},"reference_notes":"独立参考资料"})
        self.assertLess(len(json.dumps(result,ensure_ascii=False)),len(json.dumps(data,ensure_ascii=False)))
        # Unknown evidence schema/versions must retain the original data.
        only={"recent_context":[prefix],"known_context":{},"auxiliary_context":[note]}
        self.assertNotIn("auxiliary_context",cognition._preflight_projection(only))
        only["recent_context"]=[{"role":"system","content":"自定义未知前缀"}]
        self.assertEqual(cognition._preflight_projection(only),only)
        # Planning and judging use the existing context, not the B projection.
        for slot,task in (("rebuild-cognition-plan","plan"),("rebuild-cognition-judge","judge")):
            raw=cognition._messages(cognition._switch_base(None,task),data)
            self.assertIs(cognition.switch_messages("Qwen",slot,raw),raw)
            self.assertIn("先前推测，非事实",raw[1]["content"])

    def test_preflight_omits_only_generated_svg_output_hint(self):
        with tempfile.TemporaryDirectory() as root:
            chat=Chat(root,[],independent_environment=True)
            owner="test-owner"
            chat.create(owner)
            with chat.store.transaction(write=False) as db:
                plan=chat.layers.assemble(db,owner,[],"画结构图",state={"engine":"fixture"})
            recent=plan.messages[:-1]
            hints=[m for m in recent if m["role"]=="system" and "svg Markdown" in m["content"]]
            self.assertEqual(len(hints),1)
            data={"recent_context":recent,"known_context":{},"user_message":"画结构图"}
            projected=cognition._preflight_projection(data)
            self.assertNotIn(hints[0],projected["recent_context"])
            self.assertIn(hints[0],recent)
            custom={"role":"system","content":hints[0]["content"]+" 用户自定义补充"}
            data["recent_context"]=[*recent,custom]
            self.assertIn(custom,cognition._preflight_projection(data)["recent_context"])

    def test_compact_ma_aliases_and_scope_are_turn_local(self):
        from synora.runtime import Reply
        from rebuild import layers
        import copy
        refs=["ma:"+"a"*32,"ma:"+"b"*32]
        rows=[{"source":refs[0],"role":"user","quote":"我喜欢橘子","confidence":"tentative",
               "status":"historical_dialogue_not_verified_fact"},
              {"source":refs[1],"role":"user","quote":"现在更喜欢苹果","supersedes":refs[0],
               "old_quote":"我喜欢橘子","new_quote":"现在更喜欢苹果",
               "status":"historical_dialogue_not_verified_fact"}]
        scope={"total_completed_turns":20,"visible_turns":5,"omitted_earlier_turns":15,
               "first_visible_turn":16,"complete_history":False}
        known={"ma_candidates":rows,"history_scope":scope}
        original=copy.deepcopy(known)
        prefix={"role":"system","content":"身份\n\n"+layers.COGNITION_PROTOCOL}
        raw,_=cognition._preflight_messages(None,"现在喜欢什么",[prefix,{"role":"user","content":"现在喜欢什么"}],known,{})
        sent=cognition.switch_messages("Qwen","rebuild-cognition-preflight",raw)
        projected=json.loads(sent[1]["content"])["known_context"]
        self.assertEqual(known,original)
        self.assertEqual([r["source"] for r in projected["ma_candidates"]],["ma:1","ma:2"])
        self.assertEqual(projected["ma_candidates"][1]["supersedes"],"ma:1")
        self.assertEqual(projected["ma_candidates"][1]["old_quote"],rows[1]["old_quote"])
        self.assertEqual(projected["ma_candidates"][1]["new_quote"],rows[1]["new_quote"])
        self.assertEqual(projected["ma_candidates"][0]["confidence"],"tentative")
        self.assertNotIn("status",projected["ma_candidates"][0])
        self.assertNotIn("omitted_earlier_turns",projected["history_scope"])
        self.assertEqual(projected["history_scope"]["first_visible_turn"],16)
        reply=Reply(json.dumps({"context":"","need":"","evidence":[{"source":"ma:2","quote":"现在更喜欢苹果"},{"source":"ma:9","quote":"无效"}]},ensure_ascii=False),{})
        restored=cognition._restore_preflight_sources(raw,sent,reply)
        evidence=json.loads(restored.text)["evidence"]
        self.assertEqual(evidence[0]["source"],refs[1])
        self.assertEqual(evidence[1]["source"],"ma:9")
        self.assertIs(cognition._restore_preflight_sources(raw,raw,reply),reply)
        self.assertEqual(json.loads(reply.text)["evidence"][0]["source"],"ma:2")
        self.assertLess(len(json.dumps(projected,ensure_ascii=False)),len(json.dumps(known,ensure_ascii=False)))
        bad={**scope,"omitted_earlier_turns":14}
        self.assertEqual(cognition._compact_preflight_metadata({"history_scope":bad})["history_scope"],bad)
        override={"preflight":{"body":"自定义规则"}}
        custom,_=cognition._preflight_messages(override,"现在喜欢什么",[prefix,{"role":"user","content":"现在喜欢什么"}],known,{})
        self.assertIs(cognition.switch_messages("Qwen","rebuild-cognition-preflight",custom,override),custom)

    def test_extra_evidence_keeps_text_and_semantic_metadata(self):
        from rebuild import layers
        import copy
        known={"long_term":[{"id":"a"*32,"body":"用户喜欢橘子","source_turn":"b"*32,"revision":3}],
               "selected":{"body":"我的猫叫小白","turn":"c"*32},
               "recall":{"body":"过去的认知摘要","turn":"d"*32,"observed_at":12345.0}}
        original=copy.deepcopy(known)
        prefix={"role":"system","content":"身份\n\n"+layers.COGNITION_PROTOCOL}
        messages=[prefix,{"role":"user","content":"你记得什么"}]
        raw,_=cognition._preflight_messages(None,"你记得什么",messages,known,{})
        sent=cognition.switch_messages("Qwen","rebuild-cognition-preflight",raw)
        compact=json.loads(sent[1]["content"])["known_context"]
        self.assertEqual(known,original)
        self.assertEqual(compact,{"long_term":[{"body":"用户喜欢橘子"}],
            "selected":{"body":"我的猫叫小白"},"recall":{"body":"过去的认知摘要","observed_at":12345.0}})
        self.assertEqual(cognition.source_evidence([
            {"source":"long_term","quote":"喜欢橘子"},{"source":"selected","quote":"我的猫叫小白"}],
            known,messages),[{"source":"long_term","quote":"喜欢橘子"},{"source":"selected","quote":"我的猫叫小白"}])
        self.assertLess(len(json.dumps(compact,ensure_ascii=False)),len(json.dumps(known,ensure_ascii=False)))
        extra={"long_term":[{**known["long_term"][0],"custom":"不可省略"}]}
        self.assertEqual(cognition._compact_preflight_metadata(extra),extra)

    def test_builtin_ace_catalogue_only_is_compact(self):
        import copy
        options={k:{**v,"revision":0} for k,v in ace.ROUTES.items()}
        raw,_=cognition._preflight_messages(None,"你好",[],{}, {})
        raw[0]["content"]+=ace.call_teaching_prompt(options)
        sent=cognition.switch_messages("Qwen","rebuild-cognition-preflight",raw,options=options)
        self.assertEqual(json.loads(sent[1]["content"])["task_runtime"]["ace_routes"],
                         {"A":"直接交流","B":"认知→交流","C":"交流→认知→可选交流"})
        custom=copy.deepcopy(options)
        custom["D"]={"name":"额外查询","steps":["tool","dialogue"],"revision":1}
        raw,_=cognition._preflight_messages(None,"你好",[],{}, {})
        raw[0]["content"]+=ace.call_teaching_prompt(custom)
        sent=cognition.switch_messages("Qwen","rebuild-cognition-preflight",raw,options=custom)
        self.assertEqual(json.loads(sent[1]["content"])["task_runtime"]["ace_routes"],
                         {k:{"name":v["name"],"steps":v["steps"]} for k,v in custom.items()})

    def test_active_override_and_permission_suffix_preserved(self):
        prompts={"preflight":{"body":"管理员自定义规则"},
                 "review":{"body":"不应发送的其他任务自定义内容"}}
        raw,suffix=cognition._preflight_messages(prompts,"测试",[],{}, {},ma_lookup_available=True)
        wrapped=cognition.switch_messages("Qwen","rebuild-cognition-preflight",raw,prompts)
        self.assertIs(wrapped,raw)
        self.assertIn("管理员自定义规则",wrapped[0]["content"])
        self.assertNotIn("不应发送的其他任务自定义内容",wrapped[0]["content"])
        self.assertTrue(json.loads(wrapped[1]["content"])["known_context"]["ma_lookup_available"])
        self.assertEqual(suffix,"")
        raw,_=cognition._preflight_messages(None,"测试",[],{}, {})
        offline=cognition.switch_messages("Qwen","rebuild-cognition-preflight",raw)
        tools={cognition.web.TOOL:("本轮许可的公开搜索工具说明",None)}
        raw,suffix=cognition._preflight_messages(None,"测试",[],{},tools)
        raw[0]["content"]+=suffix
        online=cognition.switch_messages("Qwen","rebuild-cognition-preflight",raw,tools=tools)
        self.assertTrue(online[0]["content"].startswith(offline[0]["content"]))
        self.assertNotIn("web_search",json.loads(offline[1]["content"])["task_runtime"])
        self.assertIs(json.loads(online[1]["content"])["task_runtime"]["web_search"],True)
        self.assertIn("web_lookup",online[0]["content"])
        raw[0]["content"]+="\n意外的调用者规则"
        self.assertIs(cognition.switch_messages("Qwen","rebuild-cognition-preflight",raw,tools=tools),raw)

    def test_feedback_and_judge_conditional_rules(self):
        from rebuild import feedback
        routes={"A":{"name":"A","steps":["dialogue"]}}
        prompts={"selection":{"body":"自定义选择"},"promotion":{"body":"自定义晋升"}}
        body=cognition._switch_base(prompts,"feedback")+cp.text(prompts,"selection")+cp.text(prompts,"promotion")+cp.REVISIONS+ace.TEACHING_PROTOCOL+feedback.MA_REVIEW_INSTRUCTION
        raw=cognition._messages(body,{"observation":{"user":"synthetic"},"ace_routes":routes})
        m=cognition.switch_messages("Qwen","rebuild-feedback",raw,prompts,feedback_selection=True,feedback_teaching=True,feedback_ma=True)
        self.assertIs(m,raw)
        raw=cognition._messages(cognition._switch_base(None,"judge")+cognition.MA_EVIDENCE_INSTRUCTION+ace.call_teaching_prompt(routes),{"my_draft":"synthetic"})
        m=cognition.switch_messages("Qwen","rebuild-cognition-judge",raw,options=routes,judge_ma=True)
        self.assertIs(m,raw)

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
            self.assertEqual(q.requests[0][0]["content"],cognition.COMPACT_PREFLIGHT+cognition.COMPACT_ACE)
            pre=json.loads(q.requests[0][1]["content"])
            self.assertNotIn("【认知通信协议】",pre["recent_context"][0]["content"])
            self.assertIn("【认知通信协议】",ds.requests[0][0]["content"])
            with chat.store.transaction(write=False) as db:
                suffix=ace.call_teaching_prompt(ace.routes(db,owner))
            self.assertEqual(q.requests[1][0]["content"],cp.text(None,"plan")+suffix)
            self.assertEqual(q.requests[2][0]["content"],cp.text(None,"review")+suffix)
            self.assertTrue(q.requests[3][0]["content"].startswith(cp.text(None,"feedback")))
            self.assertEqual(len({r[0]["content"] for r in q.requests}),4)
            for request in q.requests:
                self.assertNotIn("task",json.loads(request[-1]["content"]))
            self.assertNotIn('"task":"',ds.requests[0][-1]["content"])

if __name__=="__main__":
    unittest.main()

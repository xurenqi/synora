import json
import tempfile
import unittest
import uuid
from rebuild.chat import Chat
from rebuild import ace,observe,cognition
from synora.runtime import Reply

class Recorder:
    def __init__(self,name,outputs,log):
        self.name=name
        self.model="test"
        self.outputs=list(outputs)
        self.log=log
        self.requests=[]
    async def complete(self,messages):
        self.log.append(self.name)
        self.requests.append(messages)
        value=self.outputs.pop(0)
        if isinstance(value,Exception): raise value
        return Reply(value,{})

def tid(): return uuid.uuid4().hex

def auxiliary_block(request):
    assert request[-2]["role"]=="user"
    heading,body=request[-2]["content"].split("\n",1)
    assert heading=="【程序辅助资料，非用户发言】"
    return json.loads(body)["auxiliary_context"]

def cognitive_evidence(request):
    rows=[m["content"] for m in auxiliary_block(request) if m["source"]=="cognition_evidence"]
    assert len(rows)==1
    return rows[0]

class DispatchTests(unittest.TestCase):
    def run_route(self,route,ds_outputs,q_outputs,text="你好",tool=None):
        with tempfile.TemporaryDirectory() as root:
            log=[]
            ds=Recorder("dialogue-model",ds_outputs,log)
            q=Recorder("cognition-model",q_outputs,log)
            chat=Chat(root,[ds,q],independent_environment=True,cognitive_tools=tool or {})
            owner="a"; session=chat.create(owner)
            from rebuild import cognitive_prompts as cp
            cp.set_role(chat.store,owner,q.name,chat.runtime.providers)
            ace.save_settings(chat.store,owner,"manual",route,False)
            turn=tid()
            result=chat.send(owner,session,turn,ds.name,text)
            snap=observe.snapshot(chat,owner,session,turn)
            self.assertEqual(result["state"],"done")
            self.assertEqual(snap["ace_dispatch"]["route"],route)
            self.assertEqual(len(log),snap["call_count"])
            self.assertEqual(chat.send(owner,session,turn,ds.name,text),result)
            self.assertEqual(len(log),snap["call_count"])
            return result["answer"],log,ds.requests,q.requests,snap

    def test_shared_fuzzy_control_markers(self):
        from rebuild import cognition_format as fmt
        for value in ("<RECALL/>","recall/","<RECALL","RECALL","我需要想想 recall/","＜ＲＥＣＡＬＬ／＞"):
            with self.subTest(value=value):
                self.assertEqual(fmt.control_signal(value),"recall")
        for value in ("RECAL","I recall the story.","这里是 `<RECALL/>` 的示例","我不知道。"):
            self.assertIsNone(fmt.control_signal(value))
        self.assertIsNone(fmt.control_signal("<UNKNOWN/>"))
        self.assertEqual(fmt.control_signal("<RECALL/> <UNKNOWN/>"),"recall")
        self.assertAlmostEqual(fmt.keyword_similarity("recall/","<RECALL/>"),7/9)

    def test_fuzzy_recall_once_and_no_selector_identity(self):
        plan='{"allow":true,"tool":"session_history","args":{"order":"oldest","role":"user","query":""}}'
        for final,expected in (("最终回答。","最终回答。"),("还要想想 recall/","我不知道。")):
            with self.subTest(final=final):
                answer,log,ds,q,snap=self.run_route("A",["我需要想想 recall/",final],[plan],"以前聊过什么？")
                self.assertEqual(answer,expected)
                self.assertEqual(log,["dialogue-model","cognition-model","dialogue-model"])
                self.assertEqual(len(q),1)
                self.assertIn("<RECALL/>",ds[0][0]["content"])
                self.assertNotIn("<UNKNOWN/>",ds[0][0]["content"])
                self.assertNotIn("cognition-model","\n".join(m["content"] for request in ds for m in request))
        answer,log,_,_,_=self.run_route("A",["这件事我暂时不清楚。"],[])
        self.assertEqual((answer,log),("这件事我暂时不清楚。",["dialogue-model"]))
        answer,log,_,_,_=self.run_route("A",["<UNKNOWN/>"],[])
        self.assertEqual((answer,log),("<UNKNOWN/>",["dialogue-model"]))
        answer,log,_,_,_=self.run_route("B",["recall/"],['{"context":"","need":""}'])
        self.assertEqual((answer,log),("我不知道。",["cognition-model","dialogue-model"]))

    def test_a_explicit_demand_reuses_ma_and_single_final_reply(self):
        from unittest.mock import patch
        queries=[]
        async def with_recall(*args,**kwargs):
            kwargs["ma_lookup"]=lookup
            return await original(*args,**kwargs)
        def lookup(query):
            queries.append(query)
            return {"source":"ma_secondary_recall","evidence":[
                {"source":"ma_historical_dialogue","ref":"fixture-history",
                 "quote":"我买服务器是为了学习嵌入式。","role":"user"}]}
        original=cognition.dispatch
        plan=json.dumps({"allow":True,"tool":"ma_secondary_recall",
                         "args":{"query":"购买服务器的原因"}},ensure_ascii=False)
        with patch.object(cognition,"dispatch",with_recall):
            answer,log,ds,q,snap=self.run_route("A",[
                "<认知需求>查找购买服务器的原因</认知需求><表达>我不记得。</表达>",
                "你是为了学习嵌入式。"],[plan],"我为什么买服务器？")
            self.assertEqual(answer,"你是为了学习嵌入式。")
            self.assertEqual(log,["dialogue-model","cognition-model","dialogue-model"])
            self.assertEqual(queries,["购买服务器的原因"])
            self.assertIn("ma_secondary_recall",q[0][-1]["content"])
            self.assertIn("我买服务器是为了学习嵌入式。",cognitive_evidence(ds[-1]))
            self.assertEqual(ds[-1][-1]["content"],"我为什么买服务器？")
            answer,log,_,_,_=self.run_route("A",["你好。"],[])
            self.assertEqual((answer,log),("你好。",["dialogue-model"]))
            self.assertEqual(len(queries),1)

    def test_a_recall_ma_unavailable_is_bounded(self):
        plan='{"allow":true,"tool":"ma_secondary_recall","args":{"query":"服务器"}}'
        answer,log,_,_,_=self.run_route("A",["<RECALL/>"],[plan],"之前的服务器呢？")
        self.assertEqual((answer,log),("我不知道。",["dialogue-model","cognition-model"]))

    def test_recovery_receipt_is_not_a_training_label(self):
        plan='{"allow":true,"tool":"current_time","args":{}}'
        with tempfile.TemporaryDirectory() as root:
            log=[]
            ds=Recorder("dialogue-model",["<RECALL/>","现在时间已确认。","你好。"],log)
            q=Recorder("cognition-model",[plan],log)
            chat=Chat(root,[ds,q],independent_environment=True,automatic_feedback=False)
            from rebuild import cognitive_prompts as cp
            owner="a";session=chat.create(owner)
            cp.set_role(chat.store,owner,q.name,chat.runtime.providers)
            ace.save_settings(chat.store,owner,"manual","A",False)
            first,second=tid(),tid()
            self.assertEqual(chat.send(owner,session,first,ds.name,"现在几点？")["state"],"done")
            self.assertEqual(chat.send(owner,session,second,ds.name,"你好")["state"],"done")
            with chat.store.transaction(write=False) as db:
                event=db.execute("SELECT event FROM rebuild_turns WHERE id=?",(second,)).fetchone()[0]
                rows=ace.teaching_window(db,owner,session,event,q.name)
                self.assertEqual(rows[0]["recovery"],{"route":"A","result":"returned"})
                self.assertNotIn("recovery",rows[1])
                self.assertEqual(db.execute("SELECT count(*) FROM rebuild_ace_labels WHERE owner=?",(owner,)).fetchone()[0],0)
            self.assertEqual(log,["dialogue-model","cognition-model","dialogue-model","dialogue-model"])

    def test_recovery_result_distinguishes_empty_and_partial(self):
        empty={"source":"ma_secondary_recall","status":"no_candidate","evidence":[]}
        good={"source":"ma_secondary_recall","status":"candidates","evidence":[{"quote":"合成记录"}]}
        self.assertEqual(cognition._recovery_result(empty,"unavailable"),"empty")
        self.assertEqual(cognition._recovery_result(good,"selected"),"returned")
        self.assertEqual(cognition._recovery_result(cognition.FAIL,"unavailable"),"unavailable")
        combo={"source":"preflight_multi_plan","combined":{"lookup":good,
            "additional_lookups":[{"result":cognition.FAIL}]}}
        self.assertEqual(cognition._recovery_result(combo,"selected"),"partial")

    def test_ma_complementary_evidence_keeps_lookup_and_budget(self):
        from unittest.mock import Mock, patch
        candidate={"source":"ma_historical_dialogue","ref":"fixture:user",
                   "role":"user","quote":"我买了一台服务器。",
                   "status":"historical_dialogue_not_verified_fact"}
        other={"source":"ma_historical_dialogue","ref":"other:user",
               "role":"user","quote":"我想训练模型。"}
        messages=[{"role":"system","content":"base"},{"role":"user","content":"我为什么买服务器？"}]
        known={"ma_candidates":[{"source":"ma:fixture:user","quote":candidate["quote"]}]}
        proposal={"candidates":[{"ref":"fixture:user","digest":"fixture-digest"}]}
        selected=[{"source":"ma:fixture:user","quote":candidate["quote"]}]
        combined={"lookup":{"source":"ma_secondary_recall","evidence":[other]},"evidence":[]}
        runtime=Mock()
        with patch("rebuild.ma_advisor.select_evidence",return_value=(candidate,"selected")),patch.object(cognition,"_diagnostic") as receipt:
            result=cognition._attach_ma(runtime,"owner",1,messages,known,("request",proposal),selected,combined)
            self.assertEqual(result["evidence"],[candidate])
            self.assertEqual(result["lookup"],combined["lookup"])
            self.assertEqual(receipt.call_args.args[-1]["status"],"projected")
            duplicate={"lookup":combined["lookup"],"additional_lookups":[{"result":{"evidence":[candidate]}}],"evidence":[]}
            result=cognition._attach_ma(runtime,"owner",1,messages,known,("request",proposal),selected,duplicate)
            self.assertEqual(result,duplicate)
            self.assertEqual(receipt.call_args.args[-1]["status"],"duplicate_evidence")
            with patch("rebuild.layers.BUDGET",1):
                result=cognition._attach_ma(runtime,"owner",1,messages,known,("request",proposal),selected,combined)
                self.assertEqual(result,combined)
                self.assertEqual(receipt.call_args.args[-1]["status"],"context_budget")
            self.assertFalse(cognition._duplicate_ma_excerpt(candidate,{"lookup":{"query":candidate["quote"]}}))

    def test_a_direct_natural_question(self):
        answer,log,_,_,snap=self.run_route("A",["我想知道你喜欢什么。"],[])
        self.assertEqual(answer,"我想知道你喜欢什么。")
        self.assertEqual(log,["dialogue-model"])

    def test_b_preflight_actual_order_and_context(self):
        answer,log,ds,q,snap=self.run_route("B",["你好。"],
            ['{"context":"这是普通问候","need":"","ace_route":"A"}'])
        self.assertEqual(log,["cognition-model","dialogue-model"])
        self.assertFalse(any("这是普通问候" in m["content"] or "本轮补充资料" in m["content"] for m in ds[0]))
        self.assertEqual(ds[0][-1]["content"],"你好")
        self.assertEqual(snap["stages"][0]["label"],"前置认知")

    def test_c_postjudge_pass_and_revision(self):
        answer,log,_,_,_=self.run_route("C",["你好。"],
            ['{"decision":"pass","reply":"你好。","context":"","need":"","ace_route":"C"}'])
        self.assertEqual((answer,log),("你好。",["dialogue-model","cognition-model"]))
        answer,log,ds,_,_=self.run_route("C",["初次回复。","修正后回复。"],
            ['{"decision":"revise","reply":"","context":"注意用户当前问题","need":"","ace_route":"C"}'])
        self.assertEqual((answer,log),("修正后回复。",["dialogue-model","cognition-model","dialogue-model"]))
        self.assertNotIn("注意用户当前问题",ds[1][-2]["content"])
        self.assertEqual(json.loads(cognitive_evidence(ds[1]).split("\n",1)[1])["review_draft"],"初次回复。")
        self.assertIsNone(cognition.judgment_packet({"decision":"pass","reply":"内部摘要","context":"","need":""},"<想法>内部摘要</想法><表达>你好。</表达>"))

    def test_b_lookup_one_bounded_tool(self):
        looked=[]
        async def lookup(args):
            looked.append(args)
            return {"value":"example"}
        answer,log,ds,_,_=self.run_route("B",["我找到资料了。"],[
            '{"context":"","need":"查资料","ace_route":"B"}',
            '{"allow":true,"tool":"lookup","args":{},"ace_route":"B"}',
            '{"usable":true,"fields":[["value"]],"ace_route":"B"}'
        ],tool={"lookup":("只读查找",lookup)})
        self.assertEqual(looked,[{}])
        self.assertEqual(log,["cognition-model"]*3+["dialogue-model"])
        self.assertIn("example",ds[0][-2]["content"])

    def test_unavailable_cognition_fallback_no_repeat(self):
        answer,log,_,_,snap=self.run_route("C",["你好。"],[ValueError("bad model")])
        self.assertEqual(answer,"你好。")
        self.assertEqual(log,["dialogue-model","cognition-model"])
        self.assertTrue(any(x["label"]=="ACE 降级" for x in snap["stages"]))

    def test_auto_train_and_execute_selected_model(self):
        with tempfile.TemporaryDirectory() as root:
            log=[];ds=Recorder("DeepSeek",["好。"]*40,log)
            q=Recorder("Qwen",['{"context":"补充认知","need":""}']*4,log)
            chat=Chat(root,[ds,q],independent_environment=True)
            owner="a";session=chat.create(owner)
            # Purely synthetic offline samples. Diverse surface forms, separable
            # classes, chronological holdout, no production API calls.
            ace.save_settings(chat.store,owner,"shadow",None,False)
            for i in range(36):
                turn=tid()
                prompt=("晚上好今天轻松聊天你好" if i%2==0 else "查询昨天历史记录资料回忆") + str(i)
                chat.send(owner,session,turn,ds.name,prompt)
                ace.correct(chat.store,owner,turn,"A" if i%2==0 else "B",0)
            self.assertEqual(ace.view(chat.store,owner)["versions"],[])
            ace.save_settings(chat.store,owner,"auto",None,True)
            turn=tid()
            chat.send(owner,session,turn,ds.name,"晚上好今天轻松聊天你好")
            v=ace.view(chat.store,owner)
            self.assertEqual(len(v["versions"]),1)
            self.assertGreaterEqual(v["versions"][0]["agreement"],.8)
            self.assertEqual(v["predictions"][0]["dispatch"]["reason"],"cold_start")
            turn=tid()
            chat.send(owner,session,turn,ds.name,"查询昨天历史记录资料回忆")
            snap=observe.snapshot(chat,owner,session,turn)
            self.assertEqual(snap["ace_dispatch"]["route"],"B")
            self.assertEqual(snap["ace_dispatch"]["reason"],"learned")
            self.assertEqual(log[-2:],["Qwen","DeepSeek"])
            self.assertEqual(len(ace.view(chat.store,owner)["versions"]),1)
            ace.save_route(chat.store,owner,"B","变更前置",["memory_search","dialogue"],0)
            turn=tid()
            chat.send(owner,session,turn,ds.name,"查询昨天历史记录资料回忆")
            self.assertEqual(observe.snapshot(chat,owner,session,turn)["ace_dispatch"]["route"],"A")
            self.assertEqual(log[-1],"DeepSeek")

    def test_new_route_alias_and_unimplemented_composition(self):
        with tempfile.TemporaryDirectory() as root:
            log=[];ds=Recorder("DeepSeek",["好。"],log);chat=Chat(root,[ds],independent_environment=True)
            ace.save_route(chat.store,"a","D","直接路线别名",["dialogue"],0)
            ace.save_route(chat.store,"a","E","未接入能力组合",["memory_search","dialogue"],0)
            with self.assertRaises(ValueError): ace.save_settings(chat.store,"a","manual","E",False)
            ace.save_settings(chat.store,"a","manual","D",False)
            session=chat.create("a");turn=tid()
            chat.send("a",session,turn,"DeepSeek","你好")
            self.assertEqual(observe.snapshot(chat,"a",session,turn)["ace_dispatch"]["route"],"D")
            self.assertEqual(log,["DeepSeek"])

    def test_imported_policy_dispatch_without_local_evaluation(self):
        # No labels, no local holdout; the explicitly activated version is enough.
        for expected,ds_outputs,q_outputs in (
            ("A",["直接回答。"],[]),
            ("B",["结合背景回答。"],['{"context":"补充背景","need":""}']),
            ("C",["初次回复。"],['{"decision":"pass","reply":"初次回复。","context":"","need":""}']),
        ):
            with self.subTest(route=expected), tempfile.TemporaryDirectory() as root:
                log=[];ds=Recorder("DeepSeek",ds_outputs,log);q=Recorder("Qwen",q_outputs,log)
                chat=Chat(root,[ds,q],independent_environment=True)
                owner="a";session=chat.create(owner)
                ace.save_settings(chat.store,owner,"auto",None,False)
                package={"schema":"synora.aco.policy.v1","feature_id":ace.FEATURE_ID,"dimension":ace.DIM,
                    "routes":{k:{"revision":0,"steps":v["steps"]} for k,v in ace.ROUTES.items()},
                    "parameters":{k:[0.0]*ace.DIM+[6.0 if k==expected else 0.0] for k in ace.ROUTES}}
                model=ace.import_policy(chat.store,owner,package)
                ace.activate(chat.store,owner,model["version"])
                self.assertEqual(ace.view(chat.store,owner)["sample_count"],0)
                turn=tid()
                self.assertEqual(chat.send(owner,session,turn,"DeepSeek","测试")["state"],"done")
                d=observe.snapshot(chat,owner,session,turn)["ace_dispatch"]
                self.assertEqual((d["route"],d["reason"]),(expected,"learned"))
                self.assertEqual(log,{"A":["DeepSeek"],"B":["Qwen","DeepSeek"],"C":["DeepSeek","Qwen"]}[expected])

    def test_auto_fallback_and_other_modes(self):
        with tempfile.TemporaryDirectory() as root:
            chat=Chat(root,[],independent_environment=True)
            owner="a"
            def choose(p,available=True,version=1):
                with chat.store.transaction() as db:
                    return ace.choose_dispatch(db,owner,tid(),
                        {"version":version,"scores":p,"metrics":{}},cognition_available=available)
            self.assertEqual((choose({},version=None)["route"],choose({},version=None)["reason"]),("A","cold_start"))
            self.assertEqual((choose({"A":.10,"B":.70,"C":.20})["route"],choose({"A":.10,"B":.70,"C":.20})["reason"]),("B","learned"))
            self.assertEqual(choose({"A":.11,"B":.80,"C":.09})["route"],"B")
            self.assertEqual(choose({"A":.11,"B":.80,"C":.09},False)["route"],"A")
            ace.save_route(chat.store,owner,"D","unsupported",["memory_search","dialogue"],0)
            self.assertEqual(choose({"D":.9,"B":.1})["route"],"A")
            ace.save_settings(chat.store,owner,"shadow",None,False)
            self.assertEqual(choose({"B":.99,"A":.01})["kind"],"legacy")
            ace.save_settings(chat.store,owner,"manual","C",False)
            self.assertEqual(choose({"A":.99,"B":.01})["route"],"C")
            ace.save_settings(chat.store,owner,"auto",None,False)
            ace.save_route(chat.store,owner,"A","modified",["cognition","dialogue"],0)
            ace.save_route(chat.store,owner,"E","direct alias",["dialogue"],0)
            self.assertEqual(choose({})["route"],"E")

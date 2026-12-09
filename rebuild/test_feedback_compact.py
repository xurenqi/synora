"""Compact feedback is a wire projection, not a new memory source."""
import copy
import json
import unittest

from rebuild import feedback, cognitive_prompts as cp


class CompactFeedbackTests(unittest.TestCase):
    def packet(self,width=6):
        ids=[format(i+100,"032x") for i in range(width)]
        bg="b:"+"7"*24
        scope={"total_completed_turns":15,"visible_turns":5,
               "omitted_earlier_turns":10,"first_visible_turn":11,
               "complete_history":False}
        memory={"id":"a"*32,"body":"合成偏好","source_turn":"b"*32,"revision":2}
        background={"base":"基础设定","L0":"","L1":"身份资料",
                    "long_term":[memory],"selected":None,"manual":{},"quote":None}
        pool={bg:background}
        window=[]
        for i,tid in enumerate(ids):
            row={"ref":str(i+1),"turn":tid,"user":"第"+str(i+1)+"轮用户原话",
                 "assistant":"第"+str(i+1)+"轮模型回复",
                 "visible_context":{"complete":True,"history_refs":["h:"+t for t in ids[:i]],
                                    "background_ref":bg,"history_scope":scope}}
            window.append(row)
            if i<width-1:
                pool["h:"+tid]={"user":row["user"],"assistant":row["assistant"]}
        window[-1]["ma_source"]={"ref":"f"*32+":user","role":"user","quote":"合成原话"}
        window[-1]["_context_pool"]=pool
        data={"observation":{k:window[-1][k] for k in ("user","assistant")},
              "identity_background":{"base_l0":"基础设定","L0":"","L1":"身份资料"},
              "owner_notes":"","previous_interpretations":[],
              "existing_long_term":[memory],
              "recent_dialogue":[{k:v for k,v in row.items() if k not in ("turn","_context_pool")} for row in window],
              "context_pool":pool,"ace_routes":{"A":{"name":"直接","steps":["chat"],"revision":3}}}
        messages=[{"role":"system","content":"synthetic"},{"role":"user","content":json.dumps(data,ensure_ascii=False,separators=(",",":"))}]
        return window,data,messages

    def test_twelve_turn_batch_retains_each_source_and_accepts_all_labels(self):
        from rebuild import ace
        window,data,messages=self.packet(12)
        wire,basis=feedback.compact_messages(messages,window)
        compact=json.loads(wire[1]["content"])
        self.assertEqual(basis,feedback.review_basis(window))
        self.assertEqual([r["ref"] for r in compact["recent_dialogue"]],[str(i) for i in range(1,13)])
        self.assertEqual(compact["observation"],{"dialogue_ref":"12"})
        routes=[{"ref":str(i),"route":"A"} for i in range(1,13)]
        reviews=[{"ref":str(i),"rating":1} for i in range(1,13)]
        note=feedback._note({"status":"done","result":json.dumps({"text":json.dumps({"note":"review","ace_routes":routes,"ma_reviews":reviews})}),"provider":"Qwen","turn":window[-1]["turn"]})
        self.assertEqual(note["ace_routes"],routes)
        self.assertEqual(note["ma_reviews"],reviews)
        self.assertEqual(ace.review_window_size({}),6)
        self.assertEqual(ace.review_window_size({"ma_review_window":12}),12)

    def test_exact_source_refs_and_scope_survive(self):
        window,data,messages=self.packet()
        before=copy.deepcopy(window)
        wire,basis=feedback.compact_messages(messages,window)
        compact=json.loads(wire[1]["content"])
        self.assertEqual(window,before)
        self.assertEqual(compact["feedback_format"],feedback.COMPACT_FORMAT)
        self.assertEqual(basis,feedback.review_basis(window))
        self.assertNotIn(basis,wire[1]["content"])
        self.assertEqual(compact["observation"],{"dialogue_ref":"6"})
        self.assertEqual(compact["identity_background"],{"background_ref":"b1"})
        self.assertEqual(compact["existing_long_term"],[{"id":"a"*32,"body":"合成偏好","revision":2}])
        self.assertEqual(compact["recent_dialogue"][-1]["ma_source"],window[-1]["ma_source"])
        self.assertEqual(compact["ace_routes"],data["ace_routes"])
        for i,row in enumerate(compact["recent_dialogue"]):
            scope=row["visible_context"]["history_scope"]
            self.assertEqual(dict(zip(feedback._SCOPE_FIELDS,scope)),window[i]["visible_context"]["history_scope"])
            for ref,orig in zip(row["visible_context"]["history_refs"],window[i]["visible_context"]["history_refs"]):
                pair=compact["context_pool"][ref]
                original=next(r for r in window if r["ref"]==pair["dialogue_ref"])
                self.assertEqual({k:original[k] for k in ("user","assistant")},data["context_pool"][orig])
        self.assertLess(len(wire[1]["content"])+len(wire[0]["content"]),len(messages[1]["content"])+len(messages[0]["content"]))
        self.assertEqual(cp.context_view(wire,feedback.SLOT)["data"],compact)

    def test_different_or_truncated_material_is_not_aliased(self):
        window,data,messages=self.packet()
        key="h:"+window[0]["turn"]
        data["context_pool"][key]["user"]="不同版本的原话"
        data["observation"]["user"]="未截断的本轮原话"
        data["identity_background"]["L1"]="当前身份已变"
        messages[1]["content"]=json.dumps(data,ensure_ascii=False,separators=(",",":"))
        wire,basis=feedback.compact_messages(messages,window)
        self.assertIsNotNone(basis)
        compact=json.loads(wire[1]["content"])
        ref=compact["recent_dialogue"][1]["visible_context"]["history_refs"][0]
        self.assertEqual(compact["context_pool"][ref],data["context_pool"][key])
        self.assertEqual(compact["observation"],data["observation"])
        self.assertEqual(compact["identity_background"],data["identity_background"])

    def test_default_prompt_compact_with_and_without_ma(self):
        from rebuild import ace
        window,data,messages=self.packet()
        original=cp.text(None,"feedback")+cp.text(None,"selection")+cp.text(None,"promotion")+cp.REVISIONS+ace.TEACHING_PROTOCOL
        for enabled in (True,False):
            if not enabled:
                window[-1].pop("ma_source",None)
                data["recent_dialogue"][-1].pop("ma_source",None)
            messages[0]["content"]=original+(feedback.MA_REVIEW_INSTRUCTION if enabled else "")
            messages[1]["content"]=json.dumps(data,ensure_ascii=False,separators=(",",":"))
            wire,basis=feedback.compact_messages(messages,window)
            self.assertIsNotNone(basis)
            instruction=wire[0]["content"]
            self.assertEqual(instruction,feedback.COMPACT_FEEDBACK_RULES+(feedback.COMPACT_MA_RULES if enabled else "")+feedback.COMPACT_GUIDE)
            self.assertLess(len(instruction),len(messages[0]["content"]))
            for key in ("note","chat_context","long_term","memory_revision","internal_state","ace_routes","prompt_suggestion","history_scope"):
                self.assertIn(key,instruction)
            self.assertEqual("ma_corrections" in instruction,enabled)
            self.assertEqual("ma_reviews" in instruction,enabled)

    def test_selective_projection_keeps_ma_and_unlabeled_history(self):
        from rebuild import ace
        window,data,messages=self.packet()
        before=copy.deepcopy(window)
        messages[0]["content"]=cp.text(None,"feedback")+cp.text(None,"selection")+cp.text(None,"promotion")+cp.REVISIONS+ace.TEACHING_PROTOCOL+feedback.MA_REVIEW_INSTRUCTION
        original,_=feedback.compact_messages(messages,window)
        wire,basis=feedback.compact_messages(messages,window,skip_refs={"1","2","3","4","5","6"})
        compact=json.loads(wire[1]["content"])
        self.assertEqual(compact["feedback_format"],feedback.SELECTIVE_FORMAT)
        self.assertEqual(window,before)
        self.assertEqual(basis,feedback.review_basis(window))
        for i,row in enumerate(compact["recent_dialogue"][:5]):
            self.assertEqual(row["visible_context"],{"complete":False,"ace_review":"already_labeled"})
            self.assertEqual(row["user"],window[i]["user"])
            self.assertEqual(row["assistant"],window[i]["assistant"])
        last=compact["recent_dialogue"][-1]
        self.assertTrue(last["visible_context"]["complete"])
        self.assertEqual(last["ma_source"],window[-1]["ma_source"])
        self.assertEqual(last["visible_context"]["history_refs"],json.loads(original[1]["content"])["recent_dialogue"][-1]["visible_context"]["history_refs"])
        self.assertLess(len(wire[1]["content"]),len(original[1]["content"]))
        custom=copy.deepcopy(messages)
        custom[0]["content"]="custom"
        wire,_=feedback.compact_messages(custom,window,skip_refs={"1"})
        self.assertEqual(json.loads(wire[1]["content"])["feedback_format"],feedback.COMPACT_FORMAT)

    def test_unused_context_pool_pruned_but_dialogue_remains(self):
        window,data,messages=self.packet()
        window[-1].pop("ma_source")
        rows,pool=feedback.compact_teaching(window,{str(i) for i in range(1,7)})
        self.assertEqual(pool,{})
        self.assertEqual(len(rows),6)
        self.assertTrue(all(row["visible_context"]["ace_review"]=="already_labeled" for row in rows))

    def test_custom_rules_and_non_six_turns_keep_original(self):
        window,data,messages=self.packet()
        self.assertEqual(feedback.compact_messages(messages,window,{"selection":{"body":"custom"}}),(messages,None))
        self.assertEqual(feedback.compact_messages(messages,window[:5]),(messages,None))

if __name__=="__main__":
    unittest.main()

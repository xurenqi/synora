import io
import json
import tempfile
import unittest
import uuid
from rebuild.chat import Chat,make_app
from rebuild import cognitive_prompts as cp,observe,longterm,ace,cognition
from rebuild.test_cognition import Sequence
from synora.store import Conflict

class PromptTests(unittest.TestCase):
    def test_versioned_prompts_and_role_switch(self):
        with tempfile.TemporaryDirectory() as root:
            ds=Sequence("DeepSeek",'{"note":"我了解了","chat_context":"","long_term":{"body":"我记得对方长期学习编程","quote":"我长期学习编程"}}')
            q=Sequence("Qwen","你好。",'{"note":"我了解了","chat_context":""}')
            chat=Chat(root,[ds,q],independent_environment=True,automatic_feedback=True)
            owner="a"
            state=cp.managed(chat.store,owner)
            self.assertEqual(state["provider"],"Qwen")
            self.assertEqual(set(state["prompts"]),set(cp.DEFAULTS))
            self.assertEqual(state["prompts"]["plan"]["revision"],0)
            cp.write(chat.store,owner,"feedback","自定义认知形成正文。",0)
            cp.write(chat.store,owner,"promotion","自定义长期晋升正文。",0)
            cp.set_role(chat.store,owner,"DeepSeek",chat.runtime.providers)
            self.assertEqual(cp.managed(chat.store,"b")["provider"],"Qwen")
            self.assertEqual(cp.managed(chat.store,"b")["prompts"]["feedback"]["body"],cp.DEFAULTS["feedback"])
            s=chat.create(owner)
            tid=uuid.uuid4().hex
            self.assertEqual(chat.send(owner,s,tid,"Qwen","我长期学习编程")["answer"],"你好。")
            self.assertEqual(len(q.requests),1)
            self.assertEqual(len(ds.requests),1)
            instruction=ds.requests[0][0]["content"]
            self.assertEqual(instruction,cp.TASK_PROTOCOL+"\n\n"+"自定义认知形成正文。"+cp.DEFAULTS["selection"]+"自定义长期晋升正文。"+cp.REVISIONS+ace.TEACHING_PROTOCOL)
            snap=observe.snapshot(chat,owner,s,tid)
            stage=next(x for x in snap["stages"] if x["label"]=="认知更新")
            self.assertEqual(stage["provider"],"DeepSeek")
            self.assertEqual(stage["cognition_prompt"]["instruction"],instruction)
            self.assertEqual(stage["cognition_prompt"]["context"]["data"]["observation"]["user"],"我长期学习编程")
            with self.assertRaises(Conflict): cp.write(chat.store,owner,"feedback","旧版本",0)
            cp.write(chat.store,owner,"feedback",cp.DEFAULTS["feedback"],1)
            self.assertEqual([v["revision"] for v in cp.managed(chat.store,owner)["prompts"]["feedback"]["history"]],[2,1,0])
            with db_read(chat) as db:
                self.assertEqual(len(longterm.entries(db,owner)),1)
            cp.set_role(chat.store,owner,"Qwen",chat.runtime.providers)
            with db_read(chat) as db:
                self.assertEqual(len(longterm.entries(db,owner)),1)
            self.assertEqual(cp.managed(chat.store,owner)["prompts"]["promotion"]["body"],"自定义长期晋升正文。")

    def test_changed_query_prompts_are_used_without_raw_draft_or_tool_payload(self):
        with tempfile.TemporaryDirectory() as root:
            ds=Sequence("DeepSeek","我想查一下天气。","明天有雨。")
            q=Sequence("Qwen",'{"thought":"","need":"查天气","reply":""}',
                '{"allow":true,"tool":"weather","args":{}}',
                '{"usable":true,"fields":[["forecast"]]}')
            async def weather(args): return {"forecast":"rain","raw_private":"do-not-project"}
            chat=Chat(root,[ds,q],independent_environment=True,
                      cognitive_tools={"weather":("查询天气",weather)})
            # Legacy query classifier is exercised explicitly in shadow mode.
            ace.save_settings(chat.store,"a","shadow",None,False)
            for name in ("classify","plan","review"):
                cp.write(chat.store,"a",name,"custom-"+name,0)
            s=chat.create("a"); tid=uuid.uuid4().hex
            self.assertEqual(chat.send("a",s,tid,"DeepSeek","明天天气")["answer"],"明天有雨。")
            with chat.store.transaction(write=False) as db:
                routes={k:{"name":v["name"],"steps":v["steps"]} for k,v in ace.routes(db,"a").items()}
            self.assertEqual([x[0]["content"] for x in q.requests],[cognition._switch_system()]*3)
            for request,task in zip(q.requests,("classify","plan","review")):
                data=json.loads(request[1]["content"])
                self.assertEqual(list(data)[-1],"task")
                self.assertEqual(data["task"],task)
                self.assertEqual(data["task_runtime"],{"ace_routes":routes,"overrides":{task:"custom-"+task},"enabled":["ace_teaching"]})
            snap=observe.snapshot(chat,"a",s,tid)
            records=[x["cognition_prompt"] for x in snap["stages"] if x.get("cognition_prompt")]
            self.assertEqual(len(records),3)
            raw=json.dumps(records)
            self.assertNotIn("do-not-project",raw)
            self.assertIn("rain",ds.requests[-1][-2]["content"])
            self.assertNotIn("do-not-project",ds.requests[-1][-2]["content"])
            self.assertIn("my_draft",records[0]["context"]["omitted_fields"])
            self.assertIn("observed_data",records[-1]["context"]["omitted_fields"])
            with self.assertRaises(KeyError): observe.snapshot(chat,"other",s,tid)

    def test_http_role_and_prompt_access(self):
        with tempfile.TemporaryDirectory() as root:
            chat=Chat(root,[Sequence("DeepSeek")],independent_environment=True)
            app=make_app(chat,lambda e:e.get("owner"),"https://example.test")
            def call(path,body=None,owner="a",origin="https://example.test"):
                raw=json.dumps(body).encode() if body is not None else b""
                status=[]
                result=app({"PATH_INFO":path,"REQUEST_METHOD":"POST" if body is not None else "GET",
                            "owner":owner,"HTTP_ORIGIN":origin,"CONTENT_TYPE":"application/json",
                            "CONTENT_LENGTH":str(len(raw)),"wsgi.input":io.BytesIO(raw)},lambda s,h:status.append(s))
                return status[0],json.loads(b"".join(result))
            self.assertTrue(call("/api/cognition/prompts",owner=None)[0].startswith("401"))
            self.assertTrue(call("/api/cognition/role",{"provider":"Qwen"})[0].startswith("400"))
            self.assertTrue(call("/api/cognition/role",{"provider":"DeepSeek"},origin="https://bad.test")[0].startswith("403"))
            self.assertTrue(call("/api/cognition/role",{"provider":"DeepSeek"})[0].startswith("200"))
            self.assertEqual(call("/api/cognition/prompts")[1]["provider"],"DeepSeek")
            self.assertTrue(call("/api/cognition/prompts",{"name":"plan","body":"新提示词","revision":0})[0].startswith("200"))
            self.assertEqual(call("/api/cognition/prompts",owner="b")[1]["prompts"]["plan"]["revision"],0)

def db_read(chat):
    return chat.store.transaction(write=False)

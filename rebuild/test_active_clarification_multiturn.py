"""Native retrieval and persisted multi-turn protocol benchmark.
All histories are fictional. Providers are scripted fixtures, not real LLMs.
Only actual historical references/quotes returned by retrieval count as hits.
"""
import json,os,time,tempfile,uuid,unittest
from pathlib import Path
from rebuild import ace,ma_settings,ma_unified
from rebuild.chat import Chat
from synora.runtime import Reply

# Diverse recall goals: format, decision, reason, scheduled date, location, preference.
# Each scenario supplies two legitimate old topics, a vague question, a short
# clarification, and a selector-style expanded query (not the answer).
CASES=[
("播客片头最终改成 FLAC 格式。","图纸归档最终改成 PDF 格式。","之前那个格式改了吗？","播客片头","播客片头最终改成什么格式","播客片头","图纸归档","FLAC"),
("青桥工具最终决定保留离线模式。","松原网站最终决定保留在线登录。","上次我们最后怎么决定的？","青桥","青桥工具上次最终决定保留什么模式","青桥工具","松原网站","离线模式"),
("放弃木架方案，因为阳台空间不足。","放弃金属架方案，因为运输太贵。","我们之前为什么放弃那个方案？","木架","之前放弃木架方案的原因","木架方案","金属架方案","阳台空间不足"),
("相机维修预约改到周日下午。","眼镜取货预约改到周四上午。","之前那个预约改到什么时候了？","相机","相机维修预约最终改期时间","相机维修","眼镜取货","周日下午"),
("旅行旧相册收在书柜左边第二层。","旧胶卷收在柜子右侧抽屉。","那东西最后收在哪儿了？","相册","旅行旧相册最后收在哪里","旅行旧相册","旧胶卷","书柜左边第二层"),
("阿桃喜欢无糖乌龙茶。","阿禾喜欢热拿铁。","她比较喜欢喝什么来着？","阿桃","阿桃喜欢喝什么饮料","阿桃","阿禾","无糖乌龙茶"),
]
def uid():return uuid.uuid4().hex
def body(messages):return "\n".join(m["content"] for m in messages)
def obj(**kw):return json.dumps({"context":"","need":"","evidence":[],**kw},ensure_ascii=False)
class Scripted:
    def __init__(self,name):
        self.name=name;self.model="offline-fixture";self.requests=[];self.fn=lambda m:"收到。"
    async def complete(self,messages):
        self.requests.append(messages)
        return Reply(self.fn(messages),{})
class MultiTurn(unittest.TestCase):
    @unittest.skipUnless(os.getenv("SYNORA_MA_MODEL_CACHE"),"requires native BGE")
    def test_native_dialogue_loop(self):
        from rebuild.ma_runtime.lexical_adapter import prior
        prior()  # Fail before testing if the production lexical dependencies are absent.
        report=[]
        for i,(left,right,initial,short,expanded,lkey,rkey,answer) in enumerate(CASES):
            with self.subTest(case=i),tempfile.TemporaryDirectory() as root:
                ds=Scripted("DeepSeek");q=Scripted("Qwen")
                chat=Chat(root,[ds,q],independent_environment=True,automatic_feedback=False,ma_available=True)
                owner="fixture-owner"
                ace.save_settings(chat.store,owner,"manual","A",False)
                refs=[]
                for fact in (left,right,"今天去超市买了牛奶。","桌上的台灯是白色的。"):
                    sid=chat.create(owner);ref=uid()
                    self.assertEqual(chat.send(owner,sid,ref,ds.name,fact)["state"],"done")
                    refs.append(ref)
                # Foreign account has an attractive distractor, never a candidate.
                other=chat.create("foreign");foreign=uid()
                ace.save_settings(chat.store,"foreign","manual","A",False)
                self.assertEqual(chat.send("foreign",other,foreign,ds.name,left+" 外部账户标记XYZ")["state"],"done")
                ma_settings.save(chat,owner,{"mode":"consume","archive":False})
                ace.save_settings(chat.store,owner,"manual","B",False)
                sid=chat.create(owner);t0=uid();t1=uid()
                info={"offered":[],"dual":False,"raw_hit":False,"expanded_hit":False}
                def select_first(m):
                    data=json.loads(m[-1]["content"])
                    self.assertEqual(data["user_message"],initial)
                    candidates=data.get("known_context",{}).get("ma_candidates",[])
                    self.assertNotIn("外部账户标记XYZ",json.dumps(data,ensure_ascii=False))
                    user=[c for c in candidates if c.get("role")=="user"]
                    info["offered"]=[c["quote"] for c in user]
                    picks=[]
                    for key in (lkey,rkey):
                        c=next((c for c in user if key in c["quote"]),None)
                        if c:picks.append({"source":c["source"],"quote":c["quote"]})
                    if len(picks)==2 and picks[0]["source"]!=picks[1]["source"]:
                        return obj(clarification=picks)
                    return obj()
                def ask(m):
                    self.assertEqual(m[-1]["content"],initial)
                    # Never count a scripted guess as grounded. The only two-option
                    # reply is permitted when both actual verified leads arrived.
                    text=body(m)
                    info["dual"]="clarification_candidates" in text and left in text and right in text
                    return f"你指的是{lkey}还是{rkey}？" if info["dual"] else "你指的是哪个对象？"
                q.fn=select_first;ds.fn=ask
                d0=len(ds.requests);q0=len(q.requests)
                first=chat.send(owner,sid,t0,ds.name,initial)
                self.assertEqual(first["state"],"done")
                with chat.store.transaction(write=False) as db:
                    observed=[json.loads(r[0]) for r in db.execute("SELECT payload FROM events WHERE actor=? AND topic='rebuild.ma.shadow'",(owner,))]
                self.assertTrue(any(x.get("turn")==t0 for x in observed),"native MA observer did not complete")
                self.assertEqual((len(ds.requests)-d0,len(q.requests)-q0),(1,1))
                # Same-scope raw-fragment baseline; independent native retrieval,
                # no new chat turn, no user data or API calls.
                raw=ma_unified.secondary_recall(chat.store,owner,"raw-control-"+t1,short,before=time.time(),visible=[t0],archive=False)
                info["raw_hit"]=any(e["ref"]==refs[0]+":user" for e in raw["evidence"])
                self.assertFalse(any(e["ref"].startswith(foreign) for e in raw["evidence"]))
                def select_second(m):
                    data=json.loads(m[-1]["content"]);recent=data.get("recent_context",[])
                    text=json.dumps(recent,ensure_ascii=False)
                    self.assertEqual(data["user_message"],short)
                    self.assertIn(initial,text)
                    self.assertIn(first["answer"],text)
                    self.assertTrue(data["known_context"].get("ma_lookup_available"))
                    # Scripted semantic rewrite uses the clarification and original goal.
                    # The target answer is not inserted into the query.
                    self.assertNotIn(answer,expanded)
                    return obj(ma_lookup={"query":expanded})
                def reply_second(m):
                    self.assertEqual(m[-1]["content"],short)
                    text=body(m)
                    self.assertIn(initial,text);self.assertIn(first["answer"],text)
                    self.assertNotIn("外部账户标记XYZ",text)
                    info["expanded_hit"]=left in text and "ma_secondary_recall" in text
                    return left if info["expanded_hit"] else "目前还不能确认。"
                q.fn=select_second;ds.fn=reply_second
                d0=len(ds.requests);q0=len(q.requests)
                second=chat.send(owner,sid,t1,ds.name,short)
                self.assertEqual(second["state"],"done")
                with chat.store.transaction(write=False) as db:
                    observed=[json.loads(r[0]) for r in db.execute("SELECT payload FROM events WHERE actor=? AND topic='rebuild.ma.shadow'",(owner,))]
                self.assertTrue(any(x.get("turn")==t1 for x in observed),"native MA observer did not complete")
                self.assertTrue("ma_secondary_recall" in body(ds.requests[-1]),"secondary recall failed to execute")
                self.assertEqual((len(ds.requests)-d0,len(q.requests)-q0),(1,1))
                self.assertEqual(second["answer"],left if info["expanded_hit"] else "目前还不能确认。")
                with chat.store.transaction(write=False) as db:
                    rows=db.execute("SELECT prompt,answer FROM rebuild_turns WHERE session=? AND state='done' ORDER BY created,rowid",(sid,)).fetchall()
                    self.assertEqual([(r["prompt"],r["answer"]) for r in rows],[(initial,first["answer"]),(short,second["answer"])])
                report.append(dict(case=i,question=initial,clarification=short,expanded=expanded,answer=second["answer"],**info))
                print("MULTITURN_CASE",json.dumps(report[-1],ensure_ascii=False),flush=True)
        if len(report)==len(CASES):
            summary={"cases":len(report),"dual_grounded":sum(r["dual"] for r in report),"raw_fragment_hit":sum(r["raw_hit"] for r in report),"expanded_query_hit":sum(r["expanded_hit"] for r in report),"provider":"scripted; native MA/BGE/M2 retrieval"}
            Path("active-clarification-multiturn.json").write_text(json.dumps({"summary":summary,"cases":report},ensure_ascii=False,indent=2))
            print("MULTITURN_METRICS",json.dumps(summary,ensure_ascii=False),flush=True)

    def test_nonclarification_contract(self):
        # These are transport/protocol checks, NOT LLM behavior metrics.
        for prompt,reply in (("早上好","早。"),("我刚说了用灰色，不用再问了。","好，用灰色。"),("那就按你刚才的方案做。","好，按刚才的方案。")):
            with self.subTest(prompt=prompt),tempfile.TemporaryDirectory() as root:
                ds=Scripted("DeepSeek");q=Scripted("Qwen")
                chat=Chat(root,[ds,q],independent_environment=True,automatic_feedback=False)
                owner="fixture";sid=chat.create(owner)
                ace.save_settings(chat.store,owner,"manual","A",False)
                ds.fn=lambda _:reply
                self.assertEqual(chat.send(owner,sid,uid(),ds.name,prompt)["answer"],reply)
                self.assertEqual((len(ds.requests),len(q.requests)),(1,0))
if __name__=="__main__":unittest.main()

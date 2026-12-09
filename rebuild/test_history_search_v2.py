import json
from rebuild.test_ace_dispatch import cognitive_evidence
import tempfile
import unittest
from rebuild.chat import Chat
from rebuild import ace,cognition,observe
from rebuild.test_ace_dispatch import Recorder,tid

class HistorySearchV2Tests(unittest.TestCase):
    def test_search_and_navigate(self):
        with tempfile.TemporaryDirectory() as root:
            prompts=["你好","我看b站","今天看番剧","对呀，我还在看b站","哔哩哔哩视频","B 站视频","无关"]
            log=[];ds=Recorder("DeepSeek",["答复"]*len(prompts)+["完成"],log)
            q=Recorder("Qwen",[],log)
            chat=Chat(root,[ds,q],independent_environment=True);owner="a";s=chat.create(owner)
            ace.save_settings(chat.store,owner,"manual","A",False)
            for p in prompts: chat.send(owner,s,tid(),ds.name,p)
            t=tid();chat.send(owner,s,t,ds.name,"当前消息 b站")
            with chat.store.transaction(write=False) as db:
                event=db.execute("SELECT event FROM rebuild_turns WHERE id=?",(t,)).fetchone()[0]
            def find(**args): return cognition.session_history(chat.store,owner,event,args)
            multi=find(keywords=["b站","哔哩哔哩"],match="any")
            self.assertEqual([m["turn_number"] for m in multi["matches"]],[2,4,5])
            self.assertEqual(find(keywords=["哔哩哔哩","视频"],match="all")["matched_turns"],1)
            second=find(query="b站",match_index=2)
            self.assertEqual(second["matches"][0]["turn_number"],4)
            self.assertEqual(second["matches"][0]["match_index"],2)
            self.assertEqual(find(query="b站",order="latest",match_index=2)["matches"][0]["turn_number"],2)
            self.assertEqual(find(query="b站",match_index=3)["matches"],[])
            neighborhood=find(turn=4,before=1,after=1,role="either")
            self.assertEqual([m["turn_number"] for m in neighborhood["matches"]],[3,4,5])
            self.assertTrue(all("assistant" in m for m in neighborhood["matches"]))
            self.assertFalse(find(turn=8,before=2)["target_found"])
            fuzzy=find(keywords=["B站","番剧"],mode="fuzzy",limit=5)
            scores=[m["score"] for m in fuzzy["matches"]]
            self.assertEqual(scores,sorted(scores,reverse=True))
            self.assertIn(6,[m["turn_number"] for m in fuzzy["matches"]])
            self.assertEqual(fuzzy["score_type"],"lexical_similarity")
            self.assertTrue(any(0<m["score"]<1 for m in find(query="看番剧视频",mode="fuzzy",limit=5)["matches"]))
            self.assertEqual(find(query="b站",limit=1)["has_more"],True)
            self.assertEqual(find(query="b站",limit=1,offset=1)["matches"][0]["turn_number"],4)
            self.assertEqual(find(query="b站",order="oldest",role="user")["matched_turns"],2)
            with self.assertRaises(KeyError): cognition.session_history(chat.store,"other",event,{"turn":1})
            for invalid in ({"session":"other"},{"turn":1,"query":"x"},{"match_index":0},{"keywords":[""]}):
                self.assertIsNone(cognition.history_query(invalid))

    def test_opt_in_followup_and_single_final_generation(self):
        with tempfile.TemporaryDirectory() as root:
            log=[];ds=Recorder("DeepSeek",["答复","答复","答复","答案"],log)
            q=Recorder("Qwen",[
                '{"context":"","need":"","history_lookup":{"query":"b站","role":"user","order":"oldest"},"continue_lookup":true}',
                '{"history_lookup":{"turn":3,"before":1,"role":"either"},"continue_lookup":false}'
            ],log)
            chat=Chat(root,[ds,q],independent_environment=True);owner="a";s=chat.create(owner)
            ace.save_settings(chat.store,owner,"manual","A",False)
            for p in ("看b站","其他","又看b站"): chat.send(owner,s,tid(),ds.name,p)
            ace.save_settings(chat.store,owner,"manual","B",False)
            t=tid();self.assertEqual(chat.send(owner,s,t,ds.name,"第二次提到b站前在说什么")["answer"],"答案")
            self.assertEqual(log,["DeepSeek"]*3+["Qwen","Qwen","DeepSeek"])
            prior=json.loads(q.requests[1][-1]["content"])["observed_history"]
            self.assertEqual([m["turn_number"] for m in prior[0]["result"]["matches"]],[1,3])
            result=json.loads(cognitive_evidence(ds.requests[-1]).split("\n",1)[1])
            self.assertEqual([m["turn_number"] for m in result["additional_lookups"][0]["result"]["matches"]],[2,3])
            self.assertEqual(result["followup_status"],"complete")
            snap=observe.snapshot(chat,owner,s,t)
            self.assertEqual(snap["call_count"],3)
            self.assertIn("历史追查 1",[x["label"] for x in snap["stages"]])

    def test_duplicate_followup_stops_without_losing_initial_result(self):
        with tempfile.TemporaryDirectory() as root:
            log=[];ds=Recorder("DeepSeek",["答复","答案"],log)
            q=Recorder("Qwen",[
                '{"context":"","need":"","history_lookup":{"query":"b站","role":"user","order":"oldest"},"continue_lookup":true}',
                '{"history_lookup":{"query":"b站","role":"user","order":"oldest"},"continue_lookup":true}'
            ],log)
            chat=Chat(root,[ds,q],independent_environment=True);s=chat.create("a")
            ace.save_settings(chat.store,"a","manual","A",False);chat.send("a",s,tid(),ds.name,"b站")
            ace.save_settings(chat.store,"a","manual","B",False);chat.send("a",s,tid(),ds.name,"查之前的b站")
            result=json.loads(cognitive_evidence(ds.requests[-1]).split("\n",1)[1])
            self.assertEqual(result["followup_status"],"duplicate_stopped")
            self.assertEqual(result["lookup"]["matched_turns"],1)
            self.assertEqual(result["additional_lookups"],[])
            self.assertEqual(log,["DeepSeek","Qwen","Qwen","DeepSeek"])

if __name__=="__main__":
    unittest.main()

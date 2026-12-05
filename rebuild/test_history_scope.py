import json
import tempfile
import unittest
from rebuild.chat import Chat
from rebuild import ace, cognition, cognitive_prompts as cp
from rebuild.test_ace_dispatch import Recorder, tid

class HistoryScopeTests(unittest.TestCase):
    def test_oldest_outside_window_and_scoped_literal_queries(self):
        with tempfile.TemporaryDirectory() as root:
            log=[]
            ds=Recorder("DeepSeek",["答复"]*30+["第一条是你好。","第1轮说过你好。","找不到。"],log)
            q=Recorder("Qwen",[
                '{"context":"","need":"","history_lookup":{"order":"oldest","role":"user","query":""},"ace_route":"B"}',
                '{"context":"","need":"","history_lookup":{"order":"oldest","role":"user","query":"你好"}}',
                '{"context":"","need":"","history_lookup":{"order":"oldest","role":"user","query":"不存在的原话"}}'
            ],log)
            chat=Chat(root,[ds,q],independent_environment=True)
            owner="a";s=chat.create(owner);ace.save_settings(chat.store,owner,"manual","A",False)
            for i in range(30):
                chat.send(owner,s,tid(),ds.name,"你好" if i==0 else "交流"+str(i))
            ace.save_settings(chat.store,owner,"manual","B",False)
            turns=[]
            for prompt in ("最早一条我说了什么","我以前有没有说你好","我以前有没有说不存在的原话"):
                t=tid();turns.append(t)
                self.assertEqual(chat.send(owner,s,t,ds.name,prompt)["state"],"done")
            self.assertEqual(log,["DeepSeek"]*30+["Qwen","DeepSeek"]*3)
            data=json.loads(q.requests[0][-1]["content"])
            self.assertEqual(data["known_context"]["history_scope"],{"total_completed_turns":30,
                "visible_turns":10,"omitted_earlier_turns":20,"first_visible_turn":21,"complete_history":False})
            self.assertFalse(any(m["content"]=="你好" for m in data["recent_context"]))
            self.assertIn("history_lookup",q.requests[0][0]["content"])
            self.assertIn("不能把可见第一条说成全会话第一条",q.requests[0][0]["content"])
            first=json.loads(ds.requests[-3][-2]["content"].split("\n",1)[1])
            self.assertEqual(first["lookup"]["matches"][0]["user"]["text"],"你好")
            self.assertEqual(first["lookup"]["matches"][0]["turn_number"],1)
            second=json.loads(ds.requests[-2][-2]["content"].split("\n",1)[1])
            self.assertEqual(second["lookup"]["matched_turns"],1)
            self.assertEqual(second["lookup"]["matches"][0]["turn_number"],1)
            third=json.loads(ds.requests[-1][-2]["content"].split("\n",1)[1])
            self.assertEqual(third["lookup"]["matched_turns"],0)
            self.assertEqual(third["lookup"]["matches"],[])
            with chat.store.transaction(write=False) as db:
                event=db.execute("SELECT event FROM rebuild_turns WHERE id=?",(turns[0],)).fetchone()[0]
                meta=json.loads(db.execute("SELECT payload FROM events WHERE seq=?",(event,)).fetchone()[0])
                self.assertEqual(meta["layer_view"]["history_scope"],data["known_context"]["history_scope"])
                self.assertEqual(db.execute("SELECT count(*) FROM events WHERE topic='rebuild.cognition.lookup' AND json_extract(payload,'$.chat_event')=?",(event,)).fetchone()[0],1)
            self.assertEqual(cognition.session_history(chat.store,owner,event,{"order":"latest","role":"user","query":""})["matches"][0]["turn_number"],30)
            with self.assertRaises(KeyError):
                cognition.session_history(chat.store,"other",event,{"order":"oldest","role":"user","query":""})
            with self.assertRaises(ValueError):
                cognition.session_history(chat.store,owner,event,{"order":"oldest","role":"user","query":"","session":"other"})
            self.assertEqual(len(chat.history(owner,s)),33)

    def test_full_history_no_query_needed_and_invalid_arguments(self):
        with tempfile.TemporaryDirectory() as root:
            log=[];ds=Recorder("DeepSeek",["答复","记得"],log)
            q=Recorder("Qwen",['{"context":"已经可见","need":""}'],log)
            chat=Chat(root,[ds,q],independent_environment=True)
            owner="a";s=chat.create(owner);ace.save_settings(chat.store,owner,"manual","A",False)
            chat.send(owner,s,tid(),ds.name,"你好")
            ace.save_settings(chat.store,owner,"manual","B",False)
            chat.send(owner,s,tid(),ds.name,"刚才说过什么")
            data=json.loads(q.requests[0][-1]["content"])
            self.assertTrue(data["known_context"]["history_scope"]["complete_history"])
            self.assertEqual(log,["DeepSeek","Qwen","DeepSeek"])
            self.assertNotIn("history_lookup",cognition.preflight_packet({"context":"","need":"","history_lookup":{"order":"oldest","role":"user","query":"" ,"scope":"all"}}))
            self.assertIsNone(cognition.history_query({"order":"oldest","role":"user","query":"x"*101}))

if __name__=="__main__":
    unittest.main()

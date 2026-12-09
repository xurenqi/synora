import json
from rebuild.test_ace_dispatch import cognitive_evidence
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from rebuild.chat import Chat
from rebuild import ace, cognition
from rebuild.test_ace_dispatch import Recorder, tid

class OnDemandClockTests(unittest.TestCase):
    def test_clock_direct_b_route(self):
        with tempfile.TemporaryDirectory() as root:
            log=[]
            ds=Recorder("DeepSeek",["已读取当前时间"],log)
            q=Recorder("Qwen",['{"context":"","need":"","time_lookup":{},"ace_route":"B"}'],log)
            chat=Chat(root,[ds,q],independent_environment=True)
            owner="a";s=chat.create(owner)
            ace.save_settings(chat.store,owner,"manual","B",False)
            before=datetime.now(timezone.utc)
            turn=tid()
            self.assertEqual(chat.send(owner,s,turn,ds.name,"现在几点")["state"],"done")
            after=datetime.now(timezone.utc)
            self.assertEqual(log,["Qwen","DeepSeek"])
            data=json.loads(cognitive_evidence(ds.requests[-1]).split("\n",1)[1])
            clock=data["lookup"]
            self.assertEqual(clock["source"],"server_clock")
            self.assertEqual(clock["timezone"],"Asia/Shanghai")
            self.assertEqual(datetime.fromisoformat(clock["datetime"]).utcoffset(),timedelta(hours=8))
            instant=datetime.fromisoformat(clock["utc"])
            self.assertLessEqual(before-timedelta(seconds=1),instant)
            self.assertLessEqual(instant,after)
            self.assertEqual(datetime.fromisoformat(clock["datetime"]),instant)
            with chat.store.transaction(write=False) as db:
                event=db.execute("SELECT event FROM rebuild_turns WHERE id=?",(turn,)).fetchone()[0]
                row=db.execute("SELECT payload FROM events WHERE topic='rebuild.cognition.lookup' AND json_extract(payload,'$.chat_event')=?",(event,)).fetchall()
                self.assertEqual(len(row),1)
                self.assertEqual(json.loads(row[0][0])["tool"],"current_time")

    def test_no_lookup_without_selection(self):
        with tempfile.TemporaryDirectory() as root:
            log=[];ds=Recorder("DeepSeek",["你好","没有查询"],log)
            q=Recorder("Qwen",['{"context":"","need":""}'],log)
            chat=Chat(root,[ds,q],independent_environment=True);owner="a";s=chat.create(owner)
            ace.save_settings(chat.store,owner,"manual","A",False)
            chat.send(owner,s,tid(),ds.name,"你好")
            ace.save_settings(chat.store,owner,"manual","B",False)
            chat.send(owner,s,tid(),ds.name,"现在几点")
            self.assertEqual(log,["DeepSeek","Qwen","DeepSeek"])
            self.assertFalse(any("本轮补充资料" in m["content"] for m in ds.requests[-1]))
            with chat.store.transaction(write=False) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM events WHERE topic='rebuild.cognition.lookup'").fetchone()[0],0)

    def test_timezone_and_invalid_selection(self):
        self.assertEqual(datetime.fromisoformat(cognition.current_time({"timezone":"Asia/Tokyo"})["datetime"]).utcoffset(),timedelta(hours=9))
        self.assertIsNone(cognition.time_query({"timezone":"not/a/zone"}))
        self.assertIsNone(cognition.time_query({"timezone":"../etc/passwd"}))
        self.assertIsNone(cognition.time_query({"timezone":"UTC","command":"date"}))
        self.assertTrue(cognition.preflight_packet({"context":"","need":"","time_lookup":{"timezone":"invalid"}})["lookup_unavailable"])
        both=cognition.preflight_packet({"context":"","need":"","time_lookup":{},"history_lookup":{"order":"oldest","role":"user","query":""}})
        self.assertTrue(both["lookup_unavailable"])
        self.assertNotIn("time_lookup",both)

    def test_existing_planner_clock_needs_no_review(self):
        with tempfile.TemporaryDirectory() as root:
            log=[];ds=Recorder("DeepSeek",["已查询"],log)
            q=Recorder("Qwen",['{"context":"","need":"获取当前时间"}','{"allow":true,"tool":"current_time","args":{"timezone":"UTC"}}'],log)
            chat=Chat(root,[ds,q],independent_environment=True);owner="a";s=chat.create(owner)
            ace.save_settings(chat.store,owner,"manual","B",False)
            self.assertEqual(chat.send(owner,s,tid(),ds.name,"UTC时间")["state"],"done")
            self.assertEqual(log,["Qwen","Qwen","DeepSeek"])
            result=json.loads(json.loads(cognitive_evidence(ds.requests[-1]).split("\n",1)[1])["lookup"])
            self.assertEqual(result["timezone"],"UTC")
            self.assertEqual(result["source"],"server_clock")

if __name__=="__main__":
    unittest.main()

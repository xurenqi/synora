"""Local-only MA prewarm: live-set isolation, numerical parity, and bounded scheduling."""
import os
import tempfile
import threading
import time
import unittest
import uuid
from unittest.mock import patch

from rebuild import ma_unified, ma_advisor, ma_settings
from rebuild.chat import Chat


class ScheduleTests(unittest.TestCase):
    def test_one_background_job_and_off_mode(self):
        with tempfile.TemporaryDirectory() as root:
            chat=Chat(root,[],independent_environment=True,defer_maintenance=True,ma_shadow=True)
            entered=threading.Event()
            release=threading.Event()
            finished=threading.Event()
            def work(store,owner):
                self.assertEqual(owner,"alice")
                entered.set()
                release.wait(3)
                finished.set()
            with patch.object(ma_unified,"configured",return_value="/synthetic"), patch.object(ma_unified,"warm_history",side_effect=work) as warm:
                try:
                    self.assertTrue(chat.prepare_next("alice"))
                    self.assertTrue(entered.wait(3))
                    self.assertFalse(chat.prepare_next("bob",after_turn=True))
                finally:
                    release.set()
                self.assertTrue(finished.wait(3))
                self.assertTrue(chat._ma_warm_slot.acquire(timeout=3))
                chat._ma_warm_slot.release()
                self.assertFalse(chat.prepare_next("alice"))
                self.assertEqual(warm.call_count,1)
            off=Chat(root+"/off",[],independent_environment=True,defer_maintenance=True)
            self.assertFalse(off.prepare_next("alice"))
            self.assertFalse(Chat(root+"/sync",[],independent_environment=True,ma_shadow=True).prepare_next("alice"))


@unittest.skipUnless(os.getenv("SYNORA_MA_MODEL_CACHE"),"requires local frozen BGE assets")
class RealPrewarmTests(unittest.TestCase):
    def test_live_vectors_reused_and_revalidated(self):
        import numpy as np
        from rebuild.ma_runtime.encoder import BGESmallZhEmbedder
        encoder=BGESmallZhEmbedder(os.environ["SYNORA_MA_MODEL_CACHE"])
        rows=[{"id":"a","text":"我喜欢橘子。","parent":""},
              {"id":"b","text":"我也喜欢葡萄。","parent":"a"}]
        encoder.begin_history("alice",rows)
        self.assertEqual(encoder.warm_history_batch(rows),3)
        self.assertEqual(encoder.warm_history_batch(rows),0)
        vectors=encoder.encode([rows[0]["text"],rows[1]["text"],rows[0]["text"]+" "+rows[1]["text"]])
        encoded=encoder.total_encoded
        encoder.end_history()
        encoder.begin_history("alice",rows)
        np.testing.assert_array_equal(vectors,encoder.encode([rows[0]["text"],rows[1]["text"],rows[0]["text"]+" "+rows[1]["text"]]))
        self.assertEqual(encoded,encoder.total_encoded)
        encoder.encode(["我喜欢什么？"],is_query=True)
        self.assertEqual(encoder.total_encoded,encoded+1)
        encoder.end_history()
        encoder.begin_history("alice",rows[:1])
        self.assertEqual(len(encoder._history_vectors),1)
        encoder.end_history()
        encoder.begin_history("bob",rows)
        self.assertEqual(len(encoder._history_vectors),0)
        encoder.end_history()

    def test_warm_history_does_not_read_other_owner_or_pending(self):
        with tempfile.TemporaryDirectory() as root:
            chat=Chat(root,[],independent_environment=True)
            for owner,text in (("alice","橘子是合成测试内容"),("bob","葡萄是独立合成测试内容")):
                session=chat.create(owner)
                with chat.store.transaction() as db:
                    tid=uuid.uuid4().hex
                    event=chat.store._event(db,"rebuild.chat.requested",{"turn":tid},owner)
                    db.execute("INSERT INTO rebuild_turns VALUES(?,?,?,?,?,?,?,?)",
                        (tid,session,event,"DeepSeek",text,"测试回复。","done",time.time()))
            count=ma_unified.warm_history(chat.store,"alice",budget_seconds=5)
            self.assertGreater(count,0)
            with ma_unified._LOCK:
                encoder,_=ma_unified._models(ma_unified.configured())
                self.assertEqual(encoder._history_owner,"alice")
                self.assertNotIn(encoder._history_key("葡萄是独立合成测试内容"),encoder._history_vectors)
            self.assertEqual(ma_unified.warm_history(chat.store,"alice",budget_seconds=5),0)
            session=chat.create("alice")
            with chat.store.transaction() as db:
                tid=uuid.uuid4().hex
                event=chat.store._event(db,"rebuild.chat.requested",{"turn":tid},"alice")
                db.execute("INSERT INTO rebuild_turns VALUES(?,?,?,?,?,?,?,?)",
                    (tid,session,event,"DeepSeek","新消息",None,"pending",time.time()))
            self.assertEqual(ma_unified.warm_history(chat.store,"alice",budget_seconds=5),0)
            with chat.store.transaction(write=False) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM model_calls").fetchone()[0],0)


if __name__=="__main__":
    unittest.main()

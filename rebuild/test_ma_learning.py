"""End-to-end explicit relevance feedback against real Node history index."""
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch
from rebuild import ace, ma_advisor, ma_history_sync as sync, ma_learning
from rebuild.chat import Chat
from synora.runtime import Reply

Q="旧唱机转盘吱呀响"
MEM="奶奶拿蜡烛擦皮带"

class Dialogue:
    name="dialogue-model"
    model="test"
    def __init__(self):self.answers=[]
    async def complete(self,messages):return Reply(self.answers.pop(0),{})

class LearningTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ds=Dialogue()
        self.chat=Chat(self.tmp.name,[self.ds],independent_environment=True,ma_shadow=True,ma_persist=True)
        self.owner="alice"
        ace.save_settings(self.chat.store,self.owner,"manual","A",False)
        self.old=self.chat.create(self.owner)
        self.source=self.send(self.old,Q,MEM)
        self.new=self.chat.create(self.owner)
        self.request=self.send(self.new,Q,"好。")
        self.ref=self.source+":ai"
        self.assertIn(self.ref,[x["ref"] for x in self.chat.ma_feedback_options(self.owner,self.request)])

    def send(self,sid,q,a):
        self.ds.answers.append(a);req=uuid.uuid4().hex
        self.assertEqual(self.chat.send(self.owner,sid,req,self.ds.name,q)["state"],"done")
        return req

    def rate(self,rating):
        return self.chat.rate_ma(self.owner,self.request,self.ref,rating)

    def ratings(self):
        with self.chat.store.transaction(write=False) as db:
            return db.execute("SELECT count(*) FROM rebuild_ma_rating WHERE owner=?",(self.owner,)).fetchone()[0]

    def score(self,query=Q):
        with self.chat.store.transaction() as db:
            now=time.time()
            events=ma_advisor.history(db,self.owner,"",before=now)
            result=sync.sync(db,self.owner,events,query=query,day=now/86400)
        return next(r["score"] for r in result["candidates"] if r["ref"]==self.ref),result["appliedRatings"]

    def test_explicit_feedback_survives_restart_corrects_and_undoes(self):
        self.assertEqual(self.ratings(),0)
        base=self.score()[0]
        self.assertTrue(self.rate(-1)["changed"])
        self.chat=Chat(self.tmp.name,[self.ds],independent_environment=True,ma_shadow=True,ma_persist=True)
        self.assertAlmostEqual(self.score()[0],base*.5)
        self.assertFalse(self.rate(-1)["changed"])
        self.assertTrue(self.rate(1)["changed"])
        self.assertAlmostEqual(self.score()[0],base*1.5)
        self.assertEqual(self.score("蜡烛")[1],0)
        self.assertTrue(self.rate(0)["changed"])
        self.assertAlmostEqual(self.score()[0],base)

    def test_unrelated_delete_does_not_destroy_learning(self):
        unrelated=self.chat.create(self.owner)
        self.send(unrelated,"无关风铃","蓝色。")
        self.rate(1)
        self.chat.update_session(self.owner,unrelated,"delete",True)
        self.assertEqual(self.ratings(),1)
        self.assertEqual(self.score()[1],1)

    def test_source_delete_purges_rating_and_restore_does_not_revive(self):
        self.rate(1)
        self.chat.ma_persist=False
        self.chat.update_session(self.owner,self.old,"delete",True)
        self.assertEqual(self.ratings(),0)
        self.assertEqual(self.chat.ma_feedback_options(self.owner,self.request),[])
        self.chat.update_session(self.owner,self.old,"restore",True)
        self.assertEqual(self.ratings(),0)

    def test_cue_delete_purges_rating(self):
        self.rate(1)
        self.chat.update_session(self.owner,self.new,"delete",True)
        self.assertEqual(self.ratings(),0)

    def test_source_correction_removes_old_feedback(self):
        self.rate(1)
        with self.chat.store.transaction() as db:
            db.execute("UPDATE rebuild_turns SET answer='改用新皮带' WHERE id=?",(self.source,))
            result=sync.refresh(db,self.owner,before=time.time())
        self.assertEqual(result["sync"],"rebuild")
        self.assertEqual(self.ratings(),0)
        with self.assertRaises(KeyError):self.rate(1)

    def test_window_departure_and_reentry(self):
        self.rate(1)
        with patch("rebuild.ma_advisor.MAX_TURNS",1):
            with self.chat.store.transaction() as db:
                now=time.time()
                result=sync.sync(db,self.owner,ma_advisor.history(db,self.owner,"",before=now),query=Q,day=now/86400)
            self.assertEqual(result["sync"],"rebuild")
            self.assertEqual(result["appliedRatings"],0)
        self.assertEqual(self.ratings(),1)
        self.assertEqual(self.score()[1],1)

    def test_cross_account_unoffered_and_invalid_rating(self):
        with self.assertRaises(KeyError):self.chat.rate_ma("bob",self.request,self.ref,1)
        with self.assertRaises(KeyError):self.chat.rate_ma(self.owner,self.request,"unknown:ai",1)
        with self.assertRaises(ValueError):self.rate(True)
        self.assertEqual(self.chat.ma_feedback_options("bob",self.request),[])
        self.assertEqual(self.ratings(),0)

    def test_no_feedback_from_observation_or_projection(self):
        self.assertEqual(self.ratings(),0)
        self.score()
        self.assertEqual(self.ratings(),0)
        self.assertEqual(self.chat.ma_feedback_options(self.owner,self.request)[0]["rating"],0)

if __name__=="__main__":unittest.main()

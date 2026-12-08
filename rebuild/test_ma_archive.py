"""Actual FTS5 + Node old-history recall, isolated synthetic source database."""
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch
from rebuild import ace, ma_advisor, ma_archive
from rebuild.chat import Chat
from synora.runtime import Reply

Q="旧唱机转盘吱呀响"
MEM="奶奶拿蜡烛擦皮带"

class Dialogue:
    name="dialogue-model"
    model="test"
    async def complete(self,messages):return Reply("好。",{})

class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.ds=Dialogue()
        self.chat=Chat(self.tmp.name,[self.ds],independent_environment=True,ma_shadow=True,ma_persist=True,ma_archive=True)
        self.owner="alice"
        ace.save_settings(self.chat.store,self.owner,"manual","A",False)
        self.old=self.chat.create(self.owner)
        self.source=self.seed(self.old,Q,MEM)
        self.neighbor=self.seed(self.old,"唱片盒里还有舞会门票","她年轻时的纪念物")
        self.recent=self.chat.create(self.owner)
        self.bulk(self.recent,140)
    def seed(self,sid,q,a,owner=None):
        req=uuid.uuid4().hex
        with self.chat.store.transaction() as db:
            event=self.chat.store._event(db,"fixture.ma.archive",{},owner or self.owner)
            db.execute("""INSERT INTO rebuild_turns(id,session,event,provider,prompt,answer,state,created)
                VALUES(?,?,?,?,?,?,'done',?)""",(req,sid,event,self.ds.name,q,a,time.time()))
        return req
    def bulk(self,sid,n,owner=None):
        for i in range(n):self.seed(sid,"无关日常记录"+str(i),"普通答复",owner)
    def fetch(self,q=Q,owner=None):
        owner=owner or self.owner
        with self.chat.store.transaction() as db:
            before=time.time()
            recent=ma_advisor.history(db,owner,"",before=before)
            result=ma_archive.advise(db,owner,"",q,before=before,recent=recent)
        return recent,result
    def test_old_source_and_adjacent_episode_retrievable(self):
        recent,result=self.fetch()
        self.assertEqual(len(recent),256)
        self.assertNotIn(self.source+":ai",[e["id"] for e in recent])
        self.assertIn(self.source+":ai",[r["ref"] for r in result["candidates"]])
        self.assertIn(self.neighbor+":user",[r["id"] for r in result["events"]])
        self.assertLessEqual(len(result["events"]),36)
    def test_source_delete_restore_and_edit(self):
        self.fetch()
        self.chat.update_session(self.owner,self.old,"delete",True)
        self.assertEqual(self.fetch()[1]["events"],[])
        self.chat.update_session(self.owner,self.old,"restore",True)
        self.assertTrue(self.fetch()[1]["events"])
        with self.chat.store.transaction() as db:
            db.execute("UPDATE rebuild_turns SET prompt='新的无关主题',answer='新的说明' WHERE id=?",(self.source,))
        self.assertEqual(self.fetch()[1]["events"],[])
    def test_scope_and_future_exclusion(self):
        self.seed(self.chat.create("bob"),Q,"其他账号内容","bob")
        self.bulk(self.chat.create("bob"),130,"bob")
        recent,result=self.fetch(owner="bob")
        self.assertNotIn(self.source+":ai",[x["id"] for x in result["events"]])
        self.assertTrue(result["events"])
        with self.chat.store.transaction() as db:
            db.execute("UPDATE rebuild_turns SET created=? WHERE id=?",(time.time()+10000,self.source))
        self.assertEqual(self.fetch()[1]["events"],[])
    def test_chat_proposal_includes_old_reference_and_rating_option(self):
        req=uuid.uuid4().hex
        self.assertEqual(self.chat.send(self.owner,self.chat.create(self.owner),req,self.ds.name,Q)["state"],"done")
        self.assertTrue(any(x["ref"].startswith(self.source+":") for x in self.chat.ma_feedback_options(self.owner,req)))
    def test_disabled_and_archive_failure_preserve_chat(self):
        self.chat.ma_archive=False
        req=uuid.uuid4().hex
        self.assertEqual(self.chat.send(self.owner,self.chat.create(self.owner),req,self.ds.name,Q)["state"],"done")
        self.assertFalse(any(x["ref"].startswith(self.source+":") for x in self.chat.ma_feedback_options(self.owner,req)))
        self.chat.ma_archive=True
        with patch("rebuild.ma_archive.advise",side_effect=RuntimeError("offline fixture")):
            self.assertEqual(self.chat.send(self.owner,self.chat.create(self.owner),uuid.uuid4().hex,self.ds.name,Q)["state"],"done")
    def test_incremental_fts_insert_and_update(self):
        self.fetch()
        old=self.seed(self.old,"独特琥珀灯塔","北海纪念物")
        self.bulk(self.recent,130)
        self.assertIn(old+":user",[x["id"] for x in self.fetch("琥珀灯塔")[1]["events"]])
        with self.chat.store.transaction() as db:
            db.execute("UPDATE rebuild_turns SET prompt='银色玻璃灯' WHERE id=?",(old,))
        self.assertNotIn(old+":user",[x["id"] for x in self.fetch("琥珀灯塔")[1]["events"]])
        self.assertIn(old+":user",[x["id"] for x in self.fetch("银色玻璃灯")[1]["events"]])

if __name__=="__main__":unittest.main()

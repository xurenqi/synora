import json
import shutil
import tempfile
import time
import unittest
import uuid
from unittest.mock import patch
from rebuild import ace, ma_history_sync as sync, ma_persistent, cognitive_prompts as cp
from rebuild.chat import Chat
from synora.runtime import Reply

def tid():return uuid.uuid4().hex

class Dialogue:
    name="dialogue-model"
    model="test"
    def __init__(self):self.answers=[]
    async def complete(self,messages):return Reply(self.answers.pop(0),{})

class Selector:
    name="cognition-model"
    model="test"
    async def complete(self,messages):
        data=json.loads(messages[1]["content"])
        found=next((r for r in data["known_context"].get("ma_candidates",[]) if "蜡烛" in r["quote"]),None)
        ev=[{"source":found["source"],"quote":found["quote"]}] if found else []
        return Reply(json.dumps({"context":"","need":"","evidence":ev},ensure_ascii=False),{})

@unittest.skipUnless(shutil.which("node") and ma_persistent.WORKER.is_file(),"requires Node checkout")
class HistorySyncTests(unittest.TestCase):
    def setUp(self):
        self.root=tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.ds=Dialogue();self.q=Selector()
        self.chat=Chat(self.root.name,[self.ds,self.q],independent_environment=True,ma_shadow=True,ma_persist=True)
        self.owner="alice"
        ace.save_settings(self.chat.store,self.owner,"manual","A",False)
        self.sid=self.chat.create(self.owner)
    def send(self,text,answer,session=None,owner=None):
        self.ds.answers.append(answer);req=tid()
        result=self.chat.send(owner or self.owner,session or self.sid,req,self.ds.name,text)
        self.assertEqual(result,{"state":"done","answer":answer})
        return req
    def state(self,owner=None):
        with self.chat.store.transaction(write=False) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='rebuild_ma_index'").fetchone():return None
            r=db.execute("SELECT revision,snapshot FROM rebuild_ma_index WHERE owner=?",(owner or self.owner,)).fetchone()
            return (r[0],json.loads(r[1])) if r else None
    def refresh(self):
        with self.chat.store.transaction() as db:return sync.refresh(db,self.owner,before=time.time())
    def seed(self):
        return self.send("旧唱机转盘吱呀响","奶奶拿蜡烛擦皮带")
    def test_completed_turn_appends_and_restart_preserves(self):
        first=self.seed();rev,state=self.state()
        self.assertEqual(len(state["rows"]),2)
        self.chat=Chat(self.root.name,[self.ds,self.q],independent_environment=True,ma_shadow=True,ma_persist=True)
        self.assertEqual(self.refresh()["sync"],"unchanged")
        self.assertEqual(self.state(),(rev,state))
        second=self.send("唱片套里发现舞会门票","这是她的纪念物")
        newrev,new=self.state()
        self.assertEqual(newrev,rev+1)
        self.assertEqual(new["rows"][:2],state["rows"])
        self.assertEqual(new["rows"][2]["parent"],first+":ai")
        self.assertEqual(new["rows"][3]["id"],second+":ai")
        self.assertEqual(new["links"][:2],state["links"])
    def test_real_b_route_uses_persistent_proposal(self):
        self.seed()
        self.chat.ma_consume=True
        cp.set_role(self.chat.store,self.owner,self.q.name,self.chat.runtime.providers)
        ace.save_settings(self.chat.store,self.owner,"manual","B",False)
        req=self.send("旧唱机转盘吱呀响","记得。",self.chat.create(self.owner))
        with self.chat.store.transaction(write=False) as db:
            rows=[json.loads(r["payload"]) for r in db.execute("SELECT payload FROM events WHERE topic='rebuild.ma.selection' AND actor=?",(self.owner,))]
        self.assertTrue(any(r["status"]=="projected" for r in rows))
        self.assertEqual(len(self.state()[1]["rows"]),4)
    def test_delete_invalidates_even_when_disabled_restore_rebuilds(self):
        self.seed();self.chat.ma_persist=False
        self.chat.update_session(self.owner,self.sid,"delete",True)
        self.assertIsNone(self.state())
        self.chat.ma_persist=True
        self.assertEqual(self.refresh()["events"],0)
        self.chat.update_session(self.owner,self.sid,"restore",True)
        self.assertEqual(self.refresh()["events"],2)
    def test_source_change_rebuilds_without_old_text(self):
        turn=self.seed()
        with self.chat.store.transaction() as db:
            db.execute("UPDATE rebuild_turns SET answer=? WHERE id=?",("改用新的皮带",turn))
        self.assertEqual(self.refresh()["sync"],"rebuild")
        state=self.state()[1]
        self.assertNotIn("蜡烛",json.dumps(state,ensure_ascii=False))
        self.assertEqual(state["rows"][1]["text"],"改用新的皮带")
    def test_owner_isolation(self):
        self.seed()
        ace.save_settings(self.chat.store,"bob","manual","A",False)
        self.send("独立风铃","书房",self.chat.create("bob"),"bob")
        self.assertNotIn("风铃",json.dumps(self.state()[1],ensure_ascii=False))
        self.assertNotIn("唱机",json.dumps(self.state("bob")[1],ensure_ascii=False))
    def test_worker_failure_and_recovery(self):
        self.seed();old=self.state()
        with patch("rebuild.ma_persistent.invoke",side_effect=RuntimeError("fixture failure")):
            self.send("新经历","正常回复")
        self.assertEqual(self.state(),old)
        self.assertEqual(self.refresh()["added"],2)
        self.assertEqual(len(self.state()[1]["rows"]),4)
    def test_disabled_has_no_index(self):
        self.chat.ma_persist=False
        self.seed()
        self.assertIsNone(self.state())
    def test_sensitive_filtered_and_parent_broken(self):
        self.send("密码示例：假密码","普通历史回答")
        state=self.state()[1]
        self.assertEqual(len(state["rows"]),1)
        self.assertEqual(state["rows"][0]["parent"],"")
        self.assertNotIn("假密码",json.dumps(state,ensure_ascii=False))

if __name__=="__main__":unittest.main()

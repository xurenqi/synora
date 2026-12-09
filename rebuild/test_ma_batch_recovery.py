"""SQLite contract tests for correction links and completed review recovery."""
import json
import sqlite3
import unittest
from unittest.mock import patch

from rebuild import ma_advisor, ma_learning, ma_supersedes, ma_batch, feedback


class Ledger:
    @staticmethod
    def _event(db, topic, payload, actor):
        return db.execute(
            "INSERT INTO events(topic,payload,actor,created) VALUES(?,?,?,?)",
            (topic,json.dumps(payload),actor,100),
        ).lastrowid


class CorrectionRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.row_factory=sqlite3.Row
        self.addCleanup(self.db.close)
        self.db.executescript("""
        CREATE TABLE events(seq INTEGER PRIMARY KEY,topic TEXT,payload TEXT,actor TEXT,created REAL);
        CREATE TABLE rebuild_sessions(id TEXT PRIMARY KEY,owner TEXT);
        CREATE TABLE rebuild_session_options(session TEXT,deleted_at REAL);
        CREATE TABLE rebuild_turns(id TEXT PRIMARY KEY,session TEXT,event INTEGER,state TEXT,
            prompt TEXT,answer TEXT,created REAL);
        CREATE TABLE model_calls(event_seq INTEGER,provider TEXT,slot TEXT,status TEXT,result TEXT,created REAL);
        """)
        self.old="我使用方案甲。"
        self.new="现在改用方案乙。"
        self.db.execute("INSERT INTO rebuild_sessions VALUES('s','owner')")
        for tid,body,due in (("old",self.old,False),("new",self.new,True)):
            event=Ledger._event(self.db,"rebuild.chat.requested",{"ma_review_due":due},"owner")
            self.db.execute("INSERT INTO rebuild_turns VALUES(?,?,?,'done',?,'收到',?)",
                            (tid,"s",event,body,event))
        self.event=event
        ma_learning.remember_offers(self.db,"owner","new",self.new,{"candidates":[
            {"ref":"old:user","turn":"old","role":"user","digest":ma_advisor._digest(self.old)}]})
        self.window=[{"ref":str(i),"turn":"unused"+str(i),"user":"","assistant":"",
                      "visible_context":{"complete":True}} for i in range(1,7)]
        self.window[-1].update(turn="new",user=self.new,
            ma_source={"ref":"old:user","role":"user","quote":self.old},_context_pool={})
        self.routes={"A":{"name":"A","steps":["chat"],"revision":1}}
        data={"recent_dialogue":[{k:v for k,v in r.items() if k not in ("turn","_context_pool")}
                                 for r in self.window],"context_pool":{},"ace_routes":self.routes}
        Ledger._event(self.db,"rebuild.cognition.prompt.used",{
            "chat_event":event,"provider":"Qwen","slot":feedback.SLOT,"context":{"data":data}},"owner")
        note={"note":"用户明确更新方案。","ma_corrections":[
            {"ref":"6","old_quote":self.old,"new_quote":self.new}]}
        self.db.execute("INSERT INTO model_calls VALUES(?,?,?,'done',?,?)",
                        (event,"Qwen",feedback.SLOT,json.dumps({"text":json.dumps(note)}),101))
        self.db.commit()
        self.enterContext(patch.object(ma_batch.ace,"teaching_window",return_value=self.window))
        self.enterContext(patch.object(ma_batch.ma_learning,"review_sources"))
        self.route_mock=self.enterContext(patch.object(ma_batch.ace,"routes",return_value=self.routes))
        self.teach=self.enterContext(patch.object(ma_batch.ace,"teach"))

    def links(self, owner="owner"):
        return ma_supersedes.live_links(self.db,owner,[{"id":"old:user"}],1000)

    def apply(self):
        return ma_batch.apply_completed(self.db,Ledger,"owner","s",self.event,"Qwen")

    def test_review_due_transitions_from_legacy_boundary_without_overlap(self):
        from rebuild import ace
        self.db.execute("DELETE FROM rebuild_turns")
        self.db.execute("DELETE FROM events")
        self.db.execute("INSERT INTO rebuild_sessions VALUES('other','other')")
        for i in range(1,19):
            due=ace.review_due(self.db,"owner","s")
            if i>=7:
                self.assertEqual(due,i==18)
            payload={"ma_joint_context":True,"ma_review_due":i in (6,18)}
            if i>=7:payload["ma_review_window"]=12
            event=Ledger._event(self.db,"rebuild.chat.requested",payload,"owner")
            self.db.execute("INSERT INTO rebuild_turns VALUES(?,?,?,'done',?,'收到',?)",(str(i),"s",event,"原话",event))
            if i==10:
                e=Ledger._event(self.db,"rebuild.chat.requested",{},"owner")
                self.db.execute("INSERT INTO rebuild_turns VALUES('tool','s',?,'done','tool','result',?)",(e,e))
        self.assertFalse(ace.review_due(self.db,"owner","s"))
        self.assertFalse(ace.review_due(self.db,"other","other"))

    def test_twelve_turn_confirmed_recovery_preserves_all_refs(self):
        raw=self.db.execute("SELECT payload FROM events WHERE seq=?",(self.event,)).fetchone()
        payload=json.loads(raw[0]);payload["ma_review_window"]=12
        self.db.execute("UPDATE events SET payload=? WHERE seq=?",(json.dumps(payload),self.event))
        original=self.window[-1].copy()
        self.window[:]=[{"ref":str(i),"turn":"unused"+str(i),"user":"","assistant":"","visible_context":{"complete":True}} for i in range(1,13)]
        self.window[-1].update(original,ref="12")
        p=self.db.execute("SELECT seq,payload FROM events WHERE topic='rebuild.cognition.prompt.used'").fetchone()
        receipt=json.loads(p["payload"])
        receipt["context"]["data"]["recent_dialogue"]=[{k:v for k,v in r.items() if k not in ("turn","_context_pool")} for r in self.window]
        self.db.execute("UPDATE events SET payload=? WHERE seq=?",(json.dumps(receipt),p["seq"]))
        result=json.loads(self.db.execute("SELECT result FROM model_calls").fetchone()[0])
        n=json.loads(result["text"])
        n["ma_corrections"][0]["ref"]="12"
        n["ace_routes"]=[{"ref":str(i),"route":"A"} for i in range(1,13)]
        result["text"]=json.dumps(n)
        self.db.execute("UPDATE model_calls SET result=?",(json.dumps(result),))
        self.compact_receipt()
        self.assertEqual(self.apply(),"applied")
        self.assertEqual(len(self.teach.call_args.args[4]),12)
        self.assertEqual(len(self.links()["old:user"]),1)
        self.assertEqual(self.apply(),"already_applied")

    def test_scope_idempotence_and_version_change(self):
        self.assertFalse(ma_supersedes.record(self.db,"other","new","old:user",self.old,self.new))
        self.assertFalse(ma_supersedes.record(self.db,"owner","new","old:user",self.old,"捏造的新原话"))
        self.assertTrue(ma_supersedes.record(self.db,"owner","new","old:user",self.old,self.new))
        self.assertFalse(ma_supersedes.record(self.db,"owner","new","old:user",self.old,self.new))
        self.assertEqual(len(self.links()["old:user"]),1)
        self.assertEqual(self.links("other"),{})
        self.db.execute("UPDATE rebuild_turns SET prompt='新的版本' WHERE id='new'")
        self.assertEqual(self.links(),{})

    def test_recover_confirmed_once(self):
        self.assertEqual(ma_batch.recover_oldest(self.db,Ledger,"owner","s","Qwen",self.event),"applied")
        self.assertEqual(len(self.links()["old:user"]),1)
        self.assertEqual(self.apply(),"already_applied")
        self.assertIsNone(ma_batch.recover_oldest(self.db,Ledger,"owner","s","Qwen",self.event))
        self.assertEqual(self.db.execute("SELECT count(*) FROM model_calls").fetchone()[0],1)
        self.teach.assert_called_once()

    def test_stale_window_and_uncertain_receipt(self):
        self.db.execute("UPDATE model_calls SET status='uncertain'")
        self.assertIsNone(ma_batch.recover_oldest(self.db,Ledger,"owner","s","Qwen",self.event))
        self.assertEqual(self.apply(),"unavailable")
        self.db.execute("UPDATE model_calls SET status='done'")
        self.window[-1]["user"]="窗口发生变化"
        self.assertEqual(self.apply(),"changed_window")
        self.assertEqual(self.links(),{})
        self.teach.assert_not_called()

    def test_changed_route_only_applies_ma(self):
        self.route_mock.return_value={"A":{**self.routes["A"],"revision":2}}
        self.assertEqual(self.apply(),"ma_applied_route_changed")
        self.assertEqual(len(self.links()["old:user"]),1)
        self.teach.assert_not_called()

    def compact_receipt(self, skip_refs=()):
        raw=self.db.execute("SELECT seq,payload FROM events WHERE topic='rebuild.cognition.prompt.used'").fetchone()
        packet=json.loads(raw["payload"])
        ctx=packet["context"]
        messages=[{"role":"system","content":"synthetic"},
                  {"role":"user","content":json.dumps(ctx["data"])}]
        if skip_refs:
            from rebuild import ace, cognitive_prompts as cp
            messages[0]["content"]=cp.text(None,"feedback")+cp.text(None,"selection")+cp.text(None,"promotion")+cp.REVISIONS+ace.TEACHING_PROTOCOL+feedback.MA_REVIEW_INSTRUCTION
        wire,basis=feedback.compact_messages(messages,self.window,skip_refs=skip_refs)
        self.assertIsNotNone(basis)
        ctx["data"]=json.loads(wire[1]["content"])
        ctx["review_basis"]=basis
        self.db.execute("UPDATE events SET payload=? WHERE seq=?",(json.dumps(packet),raw["seq"]))
        return packet

    def test_selective_recovery_uses_original_skip_set(self):
        self.db.execute("CREATE TABLE rebuild_ace_labels(owner TEXT,turn TEXT)")
        self.db.execute("INSERT INTO rebuild_ace_labels VALUES('owner','unused1')")
        packet=self.compact_receipt({"1"})
        self.assertEqual(packet["context"]["data"]["feedback_format"],feedback.SELECTIVE_FORMAT)
        self.db.execute("INSERT INTO rebuild_ace_labels VALUES('owner','unused2')")
        result=json.loads(self.db.execute("SELECT result FROM model_calls").fetchone()[0])
        note=json.loads(result["text"])
        note["ace_routes"]=[{"ref":"1","route":"A"},{"ref":"3","route":"A"},{"ref":[],"route":"A"}]
        result["text"]=json.dumps(note)
        self.db.execute("UPDATE model_calls SET result=?",(json.dumps(result),))
        self.assertEqual(self.apply(),"applied")
        self.assertEqual(len(self.links()["old:user"]),1)
        self.teach.assert_called_once()
        self.assertEqual(self.teach.call_args.args[4],[{"ref":"3","route":"A"}])

    def test_selective_recovery_rejects_missing_original_label(self):
        self.db.execute("CREATE TABLE rebuild_ace_labels(owner TEXT,turn TEXT)")
        self.compact_receipt({"1"})
        self.assertEqual(self.apply(),"changed_window")
        self.teach.assert_not_called()

    def test_compact_recovery_same_contract(self):
        self.compact_receipt()
        self.assertEqual(self.apply(),"applied")
        self.assertEqual(len(self.links()["old:user"]),1)
        self.assertEqual(self.apply(),"already_applied")
        self.teach.assert_called_once()

    def test_compact_recovery_rejects_changed_source_id_even_if_text_same(self):
        self.compact_receipt()
        self.window[0]["turn"]="different_source"
        self.assertEqual(self.apply(),"changed_window")
        self.assertEqual(self.links(),{})
        self.teach.assert_not_called()

    def test_compact_recovery_missing_basis_is_rejected(self):
        packet=self.compact_receipt()
        packet["context"].pop("review_basis")
        self.db.execute("UPDATE events SET payload=? WHERE topic='rebuild.cognition.prompt.used'",(json.dumps(packet),))
        self.assertEqual(self.apply(),"changed_window")
        self.assertEqual(self.links(),{})

    def test_compact_route_drift_preserves_ma_only(self):
        self.compact_receipt()
        self.route_mock.return_value={"A":{**self.routes["A"],"revision":2}}
        self.assertEqual(self.apply(),"ma_applied_route_changed")
        self.assertEqual(len(self.links()["old:user"]),1)
        self.teach.assert_not_called()

    def test_rollback_and_retry_without_another_call(self):
        self.teach.side_effect=RuntimeError("interrupted")
        self.db.execute("SAVEPOINT batch")
        with self.assertRaises(RuntimeError):
            self.apply()
        self.db.execute("ROLLBACK TO batch")
        self.db.execute("RELEASE batch")
        self.assertEqual(self.links(),{})
        self.assertFalse(ma_batch.marked(self.db,"owner",self.event,"Qwen"))
        self.teach.side_effect=None
        self.assertEqual(self.apply(),"applied")
        self.assertEqual(len(self.links()["old:user"]),1)
        ma_supersedes.remove_session(self.db,"owner","s")
        self.assertEqual(self.links(),{})


if __name__=="__main__":
    unittest.main()

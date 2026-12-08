import unittest
import tempfile
import sqlite3
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from rebuild.ma_persistent import PersistentMA

E1={"id":"e1","text":"旧唱机转盘吱呀响","day":1}
E2={"id":"e2","parent":"e1","text":"奶奶拿蜡烛擦皮带","day":2}
E3={"id":"e3","parent":"e2","text":"唱片套里发现舞会门票","day":3}
Q="旧唱机转盘吱呀响"

class PersistTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"ma.sqlite"
        self.ma=PersistentMA(self.path)

    def test_restart_keeps_graph(self):
        self.ma.observe("a",[E1,E2,E3])
        import time
        now=time.time()*1000
        before=self.ma.inspect("a",Q,day=5,now=now)
        after=PersistentMA(self.path).inspect("a",Q,day=5,now=now)
        self.assertEqual(before,after)
        self.assertEqual(after["revision"],1)

    def test_append_and_duplicate(self):
        first=self.ma.observe("a",[E1,E2])
        second=PersistentMA(self.path).observe("a",[E2,E3])
        self.assertEqual(second["added"],1)
        self.assertGreater(second["edges"],first["edges"])
        self.assertEqual(second["revision"],2)
        self.assertEqual(self.ma.observe("a",[E3])["revision"],2)

    def test_failed_batch_rollback(self):
        self.ma.observe("a",[E1])
        with self.assertRaises(RuntimeError):
            self.ma.observe("a",[E2,{**E1,"text":"changed"}])
        self.assertEqual(self.ma.stats("a")["events"],1)
        self.assertEqual(self.ma.stats("a")["revision"],1)

    def test_feedback_restart_and_undo(self):
        self.ma.observe("a",[E1,E2,E3])
        get=lambda m,q=Q:next(r for r in m.inspect("a",q,mode="A")["ma"] if r["id"]=="e2")
        base=get(self.ma)["adjusted"]
        self.ma.feedback("a",Q,"","e2",-1)
        m=PersistentMA(self.path)
        self.assertAlmostEqual(get(m)["adjusted"],base*.5)
        self.assertEqual(m.feedback("a",Q,"","e2",-1)["revision"],2)
        m.feedback("a",Q,"","e2",1)
        self.assertAlmostEqual(get(m)["adjusted"],base*1.5)
        self.assertEqual(get(m,"蜡烛")["rating"],0)
        m.feedback("a",Q,"","e2",0)
        self.assertAlmostEqual(get(m)["adjusted"],base)

    def test_confirm_idempotent(self):
        self.ma.observe("a",[E1,E2])
        self.assertTrue(self.ma.confirm("a","e2","receipt")["confirmed"])
        m=PersistentMA(self.path)
        self.assertFalse(m.confirm("a","e2","receipt")["confirmed"])
        self.assertEqual(m.stats("a")["confirmations"],1)
        self.assertEqual(m.stats("a")["revision"],2)

    def test_separate_owners(self):
        self.ma.observe("a",[E1,E2])
        self.assertEqual(self.ma.inspect("b",Q)["ma"],[])
        self.assertEqual(self.ma.stats("b")["revision"],0)
        with self.assertRaises(RuntimeError):self.ma.feedback("b",Q,"","e2",1)
        self.assertEqual(self.ma.stats("a")["ratings"],0)

    def test_read_only_and_corruption(self):
        self.ma.observe("a",[E1,E2])
        with sqlite3.connect(self.path) as db:
            before=db.execute("SELECT * FROM ma_state").fetchall()
        self.ma.inspect("a",Q)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT * FROM ma_state").fetchall(),before)
            db.execute("UPDATE ma_state SET snapshot='{}'")
        with self.assertRaises(ValueError):self.ma.stats("a")

    def test_serialized_writers(self):
        self.ma.observe("a",[E1])
        rows=[{"id":"x"+str(i),"parent":"e1","text":"独立经历"+str(i),"day":2} for i in range(4)]
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(lambda row:PersistentMA(self.path).observe("a",[row]),rows))
        self.assertEqual(self.ma.stats("a")["events"],5)
        self.assertEqual(self.ma.stats("a")["revision"],5)

if __name__=="__main__":unittest.main()

import uuid
from rebuild.test_ma_product import ProductTests
from rebuild import ma_advisor, ma_observe

class ObservationTests(ProductTests):
    def test_observation_scope_and_existing_receipts(self):
        path="/api/ma/observation"
        self.assertEqual(self.call(path,principal=None)[0],401)
        self.assertEqual(self.call(path,principal=("guest",False))[0],403)
        self.assertEqual(self.call(path)[1]["counts"]["turns"],0)
        self.mode("shadow")
        source=self.send()
        request=self.send()
        status,data=self.call(path)
        self.assertEqual(status,200)
        self.assertEqual(data["counts"]["attempted"],2)
        r=data["records"][0]
        self.assertEqual(r["turn"],request)
        self.assertEqual(r["mode"],"shadow")
        self.assertEqual(r["offered_count"],0)
        self.assertGreater(r["diagnostics"]["raw_candidates"],0)
        self.assertTrue(any(x["ref"]==source+":ai" and x["quote"]=="奶奶拿蜡烛擦皮带" for x in r["candidates"]))
        self.assertEqual(self.call(path+"/"+request,principal=("bob",True))[1]["records"],[])
        self.assertEqual(self.call(path,principal=("bob",True))[1]["counts"]["turns"],0)
        self.assertEqual(self.call(path+"/bad")[0],400)
        with self.chat.store.transaction(write=False) as db:
            sid=db.execute("SELECT session FROM rebuild_turns WHERE id=?",(source,)).fetchone()[0]
        self.chat.update_session("alice",sid,"delete",True)
        data=self.call(path+"/"+request)[1]["records"][0]
        self.assertFalse(any(x["ref"].startswith(source+":") for x in data["candidates"]))
        self.assertGreater(data["candidate_count"],0)
    def test_projection_not_proof_of_use_and_legacy(self):
        self.mode("shadow")
        self.send()
        request=self.send()
        with self.chat.store.transaction() as db:
            event=db.execute("SELECT event FROM rebuild_turns WHERE id=?",(request,)).fetchone()[0]
            db.execute("UPDATE events SET payload=json_remove(payload,'$.mode','$.offered_refs','$.diagnostics') WHERE topic='rebuild.ma.shadow' AND json_extract(payload,'$.turn')=?",(request,))
            self.chat.store._event(db,"rebuild.ma.selection",{"chat_event":event,"status":"projected","ref":"unverified:ai"},"alice")
        r=self.call("/api/ma/observation/"+request)[1]["records"][0]
        self.assertIsNone(r["mode"])
        self.assertIsNone(r["offered_count"])
        self.assertNotIn("diagnostics",r)
        self.assertEqual(r["selection"],"projected")
        self.assertNotEqual(r["generation"],"completed")
        self.assertNotIn("used",r)

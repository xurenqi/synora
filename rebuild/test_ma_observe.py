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

    def test_secondary_recall_and_direct_receipts(self):
        from rebuild import cognition, ma_unified
        from unittest.mock import patch
        self.mode("shadow")
        src=self.send(text="旧唱机转盘吱呀响")
        excluded=self.send(text="灯塔附近有海鸥")
        foreign=self.send("bob",text="另一账号的历史")
        request=self.send(text="还记得旧唱机吗")
        with self.chat.store.transaction(write=False) as db:
            event=db.execute("SELECT event FROM rebuild_turns WHERE id=?",(request,)).fetchone()[0]
            cue=ma_advisor._source(db,"alice",request,"user")
            body=ma_advisor._source(db,"alice",src,"user")
            other=ma_advisor._source(db,"alice",excluded,"user")
            secret=ma_advisor._source(db,"bob",foreign,"user")
        def item(t,body,score):
            return dict(ref=t+":user",turn=t,role="user",score=score,gain=0.0,
                        origin="recent",similarity=.61,digest=ma_advisor._digest(body),
                        historical_day=1,superseded=False)
        candidates=[item(src,body,.65),item(excluded,other,.51),item(foreign,secret,.9)]
        proposal=dict(owner="alice",request=request,candidates=candidates,diagnostics={"statement_pool":12})
        digest=ma_advisor._digest(cue)
        def observe(payload):
            cognition._diagnostic(self.chat.store,"alice",event,"rebuild.ma.secondary",{**payload,"cue_digest":digest})
        with patch.object(ma_unified,"configured",return_value=True),patch.object(ma_unified,"prepare",return_value=None),patch.object(ma_unified,"secondary_proposal",return_value=proposal):
            result=ma_unified.secondary_recall(self.chat.store,"alice",request,cue,before=100,visible=[],archive=False,observe=observe)
            self.assertEqual([x["ref"] for x in result["evidence"]],[src+":user",excluded+":user"])
            def fail(payload):raise RuntimeError("observer failed")
            self.assertEqual(ma_unified.secondary_recall(self.chat.store,"alice",request,cue,before=100,visible=[],archive=False,observe=fail),result)
        r=self.call("/api/ma/observation/"+request)[1]["records"][0]
        a=r["secondary"][0]
        self.assertEqual(a["candidate_count"],3)
        self.assertEqual(a["returned_count"],2)
        self.assertEqual(len(a["candidates"]),2)
        self.assertIsNone(a["candidates"][0]["context_retained"])
        cognition._observe_secondary_context(self.chat.store,"alice",event,{"lookup":{**result,"evidence":result["evidence"][:1]}})
        cognition._diagnostic(self.chat.store,"alice",event,"rebuild.ma.direct_projection",{
            "ref":src+":user","digest":ma_advisor._digest(body),"cue_digest":digest,"method":"semantic","route":"A"})
        r=self.call("/api/ma/observation/"+request)[1]["records"][0]
        self.assertEqual(r["direct_projection"]["candidate"]["ref"],src+":user")
        self.assertEqual(r["selection"],"projected")
        self.assertEqual([x["context_retained"] for x in r["secondary"][0]["candidates"]],[True,False])
        self.assertEqual(self.call("/api/ma/observation/"+request,principal=("bob",True))[1]["records"],[])
        with self.chat.store.transaction() as db:
            db.execute("UPDATE rebuild_turns SET prompt=? WHERE id=?",("源文已变化",src))
        r=self.call("/api/ma/observation/"+request)[1]["records"][0]
        self.assertIsNone(r["direct_projection"]["candidate"])
        self.assertEqual([x["ref"] for x in r["secondary"][0]["candidates"]],[excluded+":user"])

    def test_literal_projection_records_matching_candidate_not_rank_one(self):
        from rebuild import ma_unified
        a=self.send(text="海鸥停在灯塔上")
        b=self.send(text="旧唱机转盘吱呀响")
        request=self.send(text="我以前说过「旧唱机转盘」吗")
        with self.chat.store.transaction(write=False) as db:
            candidates=[]
            for t in (a,b):
                body=ma_advisor._source(db,"alice",t,"user")
                candidates.append(dict(ref=t+":user",turn=t,role="user",digest=ma_advisor._digest(body)))
            proposal=dict(owner="alice",request=request,candidates=candidates,diagnostics={})
            messages=[{"role":"system","content":"test"},{"role":"user","content":"我以前说过「旧唱机转盘」吗"}]
            result=ma_unified.projection(db,"alice",request,messages[-1]["content"],proposal,messages)
        self.assertIsNotNone(result)
        self.assertEqual(proposal["diagnostics"]["_projection_ref"],b+":user")

"""Local WSGI product controls, with actual Node worker and synthetic replies."""
import io,json,tempfile,unittest,uuid
from rebuild import ace
from rebuild.chat import Chat,make_app
from synora.runtime import Reply

class Dialogue:
    name="DeepSeek";model="test"
    async def complete(self,messages):return Reply("奶奶拿蜡烛擦皮带",{})

class ProductTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.chat=Chat(self.tmp.name,[Dialogue()],independent_environment=True,ma_available=True)
        self.app=make_app(self.chat,lambda e:None,"https://example.test",
            verified_principal=lambda e:e.get("principal"))
    def call(self,path,body=None,principal=("alice",True),origin="https://example.test"):
        raw=json.dumps(body).encode() if body is not None else b""
        env={"PATH_INFO":path,"REQUEST_METHOD":"POST" if body is not None else "GET",
             "CONTENT_LENGTH":str(len(raw)),"CONTENT_TYPE":"application/json",
             "wsgi.input":io.BytesIO(raw),"principal":principal,"HTTP_ORIGIN":origin}
        status=[]
        data=b"".join(self.app(env,lambda s,h:status.append(int(s.split()[0]))))
        return status[0],json.loads(data)
    def mode(self,mode,archive=False,principal=("alice",True)):
        return self.call("/api/ma/settings",{"mode":mode,"archive":archive},principal)
    def send(self,owner="alice",text="旧唱机转盘吱呀响"):
        ace.save_settings(self.chat.store,owner,"manual","A",False)
        sid=self.chat.create(owner);req=uuid.uuid4().hex
        self.assertEqual(self.chat.send(owner,sid,req,"DeepSeek",text)["state"],"done")
        return req
    def count_index(self,owner):
        with self.chat.store.transaction(write=False) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='rebuild_ma_index'").fetchone():return 0
            return db.execute("SELECT count(*) FROM rebuild_ma_index WHERE owner=?",(owner,)).fetchone()[0]
    def test_default_off_owner_mode_persistence(self):
        self.assertEqual(self.call("/api/ma/status")[1],{"mode":"off","archive":False,"available":True})
        self.send();self.assertEqual(self.count_index("alice"),0)
        self.assertEqual(self.mode("shadow")[0],200)
        self.send();self.assertEqual(self.count_index("alice"),1)
        self.send("bob");self.assertEqual(self.count_index("bob"),0)
        self.assertEqual(self.call("/api/ma/status",principal=("bob",True))[1]["mode"],"off")
        self.chat=Chat(self.tmp.name,[Dialogue()],independent_environment=True,ma_available=True)
        from rebuild import ma_settings
        self.assertEqual(ma_settings.flags(self.chat,"alice"),(True,False,True,False))
    def test_auth_origin_and_guest_boundary(self):
        for path,body in [("/api/ma/status",None),("/api/ma/feedback/"+uuid.uuid4().hex,None),
                          ("/api/ma/settings",{"mode":"shadow","archive":False}),
                          ("/api/ma/rating",{"request":"x","ref":"y","rating":1})]:
            self.assertEqual(self.call(path,body,principal=None)[0],401)
            self.assertEqual(self.call(path,body,principal=("guest",False))[0],403)
        self.assertEqual(self.call("/api/ma/settings",{"mode":"consume","archive":True},origin="https://other.test")[0],403)
        self.assertEqual(self.mode("bad")[0],400)
        self.assertNotIn("ma_available",self.call("/api/sessions",principal=("guest",False))[1])
    def test_feedback_endpoints_and_disable(self):
        self.mode("shadow")
        source=self.send();request=self.send()
        path="/api/ma/feedback/"+request
        status,options=self.call(path)
        self.assertEqual(status,200)
        ref=source+":ai"
        self.assertIn(ref,[x["ref"] for x in options["options"]])
        body={"request":request,"ref":ref,"rating":-1}
        self.assertEqual(self.call("/api/ma/rating",body)[1],{"rating":-1,"changed":True})
        self.assertEqual(self.call("/api/ma/rating",body)[1]["changed"],False)
        self.assertEqual(self.call(path,principal=("bob",True))[1],{"options":[]})
        # A disabled account rejects feedback before looking up any reference.
        self.assertEqual(self.call("/api/ma/rating",body,principal=("bob",True))[0],400)
        # Enable Bob independently to exercise the actual cross-account lookup.
        self.assertEqual(self.mode("shadow",principal=("bob",True))[0],200)
        self.assertEqual(self.call(path,principal=("bob",True))[1],{"options":[]})
        self.assertEqual(self.call("/api/ma/rating",body,principal=("bob",True))[0],404)
        self.mode("off",True)
        self.assertEqual(self.call("/api/ma/status")[1]["archive"],False)
        self.assertEqual(self.call("/api/ma/rating",body)[0],400)
        self.assertEqual(self.count_index("alice"),1)
    def test_guest_auto_consume_and_no_settings(self):
        from rebuild import ma_settings
        guest=("friend",False)
        self.assertTrue(self.call("/api/sessions",principal=guest)[1]["ma_active"])
        self.assertEqual(self.call("/api/ma/settings",{"mode":"off","archive":False},guest)[0],403)
        # A forged body flag cannot turn guest recall off, or force administrator recall on.
        ace.save_settings(self.chat.store,"friend","manual","A",False)
        for i in range(2):
            req=uuid.uuid4().hex
            status,reply=self.call("/api/send",{"session":req,"id":req,"provider":"DeepSeek",
                "text":"旧唱机转盘吱呀响","new_session":True,"guest":False,"ma":False},guest)
            self.assertEqual((status,reply["state"]),(200,"done"))
        self.assertEqual(self.count_index("friend"),1)
        self.assertEqual(self.count_index("alice"),0)
        self.assertEqual(ma_settings.flags(self.chat,"friend",guest=True),(True,True,True,False))
        with self.chat.store.transaction(write=False) as db:
            records=[json.loads(r[0]) for r in db.execute("SELECT payload FROM events WHERE actor=? AND topic='rebuild.ma.shadow'",("friend",))]
        self.assertEqual(len(records),2)
        self.assertTrue(all(r["mode"]=="consume" and r["archive"] is False for r in records))
        self.assertTrue(records[-1]["candidates"])
        self.assertEqual(self.call("/api/ma/observation/"+req,principal=guest)[0],403)
        self.assertEqual(self.call("/api/ma/observation/"+req)[1]["records"],[])
        self.assertEqual(self.call("/api/ma/status")[1]["mode"],"off")
        req=uuid.uuid4().hex
        self.assertEqual(self.call("/api/send",{"session":req,"id":req,"provider":"DeepSeek",
            "text":"测试","new_session":True,"guest":True})[0],200)
        self.assertEqual(self.count_index("alice"),0)
        self.chat.ma_available=False
        self.assertFalse(self.call("/api/sessions",principal=guest)[1]["ma_active"])
        self.assertEqual(ma_settings.flags(self.chat,"friend",guest=True),(False,False,False,False))

    def test_operator_gate(self):
        self.chat.ma_available=False
        self.assertFalse(self.call("/api/ma/status")[1]["available"])
        self.assertEqual(self.mode("consume")[0],403)
        self.assertEqual(self.call("/api/ma/feedback/"+uuid.uuid4().hex)[0],403)
    def test_mode_consume_archive_owner_scope(self):
        self.assertEqual(self.mode("consume",True)[1]["mode"],"consume")
        from rebuild import ma_settings
        self.assertEqual(ma_settings.flags(self.chat,"alice"),(True,True,True,True))
        self.assertEqual(ma_settings.flags(self.chat,"bob"),(False,False,False,False))
        self.assertEqual(self.mode("off")[1]["archive"],False)

if __name__=="__main__":unittest.main()

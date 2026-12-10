"""Current-session graph API must not cross source scope or write history."""
import json,unittest,time
from contextlib import contextmanager
from types import SimpleNamespace
from rebuild import ma_star_map, ma_advisor, ma_concept_map
from rebuild.chat import make_app
from rebuild.tests.test_ma_star_map import StarMapTests,NOW

class ScopeTests(unittest.TestCase):
    def setUp(self):
        StarMapTests.setUp(self)
        self.sid="c"*32
        self.other="d"*32
        self.db.executemany("INSERT INTO rebuild_sessions VALUES(?,?)",[(self.sid,"owner-a"),(self.other,"owner-b")])
        self.db.executemany("INSERT INTO rebuild_turns VALUES(?,?,?,?,?,?,?)",[
            ("c1",self.sid,"我喜欢海鸥","灯塔",NOW-10,30,"done"),
            ("d1",self.other,"我喜欢钢琴","音乐",NOW-9,31,"done")])
        self.db.commit()
    tearDown=StarMapTests.tearDown
    def request(self,query,principal=("owner-a",True),path="/api/ma/star-map"):
        @contextmanager
        def transaction(write=True):
            self.assertFalse(write)
            yield self.db
        chat=SimpleNamespace(store=SimpleNamespace(transaction=transaction))
        app=make_app(chat,lambda env:None,"https://example.test",verified_principal=lambda env:principal)
        headers=[]
        body=b"".join(app({"PATH_INFO":path,"REQUEST_METHOD":"GET","QUERY_STRING":query},lambda status,h:headers.append((status,dict(h)))))
        return headers[0],json.loads(body) if path.startswith("/api/") else body.decode()
    def test_three_modes(self):
        self.db.execute("PRAGMA query_only=ON")
        before=self.db.total_changes
        for mode in ("concept","semantic","raw"):
            h,g=self.request("scope=current&session="+self.sid+"&mode="+mode)
            self.assertEqual(h[0],"200 OK")
            self.assertEqual(g["status"],"ready",g)
            labels={n["label"] for n in g["nodes"]}
            self.assertFalse(labels & {"orange","fruit","guitar","钢琴","音乐"})
            if mode=="semantic":self.assertEqual(labels,{"我","海鸥"})
            else:self.assertIn("海鸥",labels)
        self.assertEqual(before,self.db.total_changes)
    def test_foreign_deleted_and_invalid(self):
        for mode in ("concept","semantic","raw"):
            q="scope=current&session="+self.other+"&mode="+mode
            self.assertEqual(self.request(q)[0][0],"403 Forbidden")
        self.assertEqual(self.request("scope=current&session="+self.sid+"&mode=wrong")[0][0],"400 Bad Request")
        self.assertEqual(self.request("scope=current&mode=concept")[0][0],"400 Bad Request")
        self.db.execute("INSERT INTO rebuild_session_options VALUES(?,?)",(self.sid,NOW))
        self.assertEqual(self.request("scope=current&session="+self.sid+"&mode=raw")[0][0],"403 Forbidden")
    def test_embed_permission(self):
        for who,expected in [(None,"401 Unauthorized"),(("owner-a",False),"403 Forbidden")]:
            self.assertEqual(self.request("embed=1",who,path="/admin/star-map")[0][0],expected)
        h,_=self.request("embed=1",path="/admin/star-map")
        self.assertIn("frame-ancestors 'self'",h[1]["Content-Security-Policy"])
        h,_=self.request("",path="/admin/star-map")
        self.assertIn("frame-ancestors 'none'",h[1]["Content-Security-Policy"])
        h,html=self.request("",path="/")
        self.assertIn("frame-src 'self'",h[1]["Content-Security-Policy"])
        self.assertIn("chat-star-dialog",html)

    def test_friend_personal_star_map(self):
        friend=("owner-b",False)
        from rebuild.ma_runtime import relation_candidates as rc
        rc.sync(self.db,"owner-b",ma_advisor.history(self.db,"owner-b","",before=time.time()))
        self.db.commit()
        self.db.execute("PRAGMA query_only=ON")
        for mode in ("concept","semantic"):
            for scope in ("global","current&session="+self.other):
                h,g=self.request("scope="+scope+"&mode="+mode,friend,path="/api/star-map")
                self.assertEqual(h[0],"200 OK")
                self.assertEqual(g["status"],"ready",g)
                labels={n["label"] for n in g["nodes"]}
                self.assertIn("钢琴",labels)
                self.assertFalse(labels & {"orange","fruit","海鸥","灯塔"})
            h,_=self.request("scope=current&session="+self.sid+"&mode="+mode,friend,path="/api/star-map")
            self.assertEqual(h[0],"403 Forbidden")
        self.assertEqual(self.request("mode=raw",friend,path="/api/star-map")[0][0],"400 Bad Request")
        self.assertEqual(self.request("mode=concept",None,path="/api/star-map")[0][0],"401 Unauthorized")
        for path in ("/admin/star-map","/api/ma/star-map"):
            self.assertEqual(self.request("",friend,path=path)[0][0],"403 Forbidden")
        h,html=self.request("embed=1",friend,path="/star-map")
        self.assertEqual(h[0],"200 OK")
        self.assertIn('data-personal="true"',html)
        self.assertIn("frame-ancestors 'self'",h[1]["Content-Security-Policy"])
        h,html=self.request("",friend,path="/")
        self.assertIn("frame-src 'self'",h[1]["Content-Security-Policy"])
if __name__=="__main__":unittest.main()

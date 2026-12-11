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
        # The personal projection must work without a persisted relation index.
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

    def test_clicked_turn_changes_current_graph(self):
        old,new,foreign="1"*32,"2"*32,"3"*32
        self.db.executemany("INSERT INTO rebuild_turns VALUES(?,?,?,?,?,?,?)",[
            (old,self.sid,"灯塔 海鸥","海边",NOW-8,40,"done"),
            (new,self.sid,"钢琴 小提琴","乐器",NOW-7,41,"done"),
            (foreign,self.other,"火车","车站",NOW-6,42,"done")])
        self.db.commit()
        self.db.execute("PRAGMA query_only=ON")
        for principal,path in [(("owner-a",True),"/api/ma/star-map"),
                               (("owner-a",False),"/api/star-map")]:
            base="scope=current&mode=concept&session="+self.sid+"&turn="
            h,a=self.request(base+old,principal,path)
            h2,b=self.request(base+new,principal,path)
            self.assertEqual(h[0],h2[0])
            self.assertEqual(h[0],"200 OK")
            self.assertEqual(a["status"],"ready",a)
            self.assertEqual(b["status"],"ready",b)
            labels={n["id"]:n["label"] for n in a["nodes"]}
            later={n["id"]:n["label"] for n in b["nodes"]}
            self.assertIn("灯塔",labels.values())
            self.assertNotIn("钢琴",labels.values())
            self.assertIn("钢琴",later.values())
            self.assertIn("钢琴",{later[k] for k in b["focus_nodes"]})
            self.assertNotIn("海鸥",{later[k] for k in b["focus_nodes"]})
            self.assertEqual(a["coverage"]["total_turns"]+1,b["coverage"]["total_turns"])
            self.assertTrue(b["coverage"]["as_of_turn"])
            self.assertEqual(b["activation_status"],"not_recorded")
            h3,only=self.request(base+new+"&window=turn",principal,path)
            self.assertEqual(h3[0],"200 OK")
            self.assertEqual(only["coverage"]["scope"],"turn")
            self.assertEqual(only["coverage"]["selected_turns"],1)
            self.assertEqual(only["coverage"]["source_events"],2)
            words={n["label"] for n in only["nodes"]}
            self.assertIn("钢琴",words)
            self.assertNotIn("海鸥",words)
            self.assertNotIn("灯塔",words)
            self.assertEqual(self.request(base+foreign+"&window=turn",principal,path)[0][0],"403 Forbidden")
            self.assertEqual(self.request("scope=global&mode=concept&window=turn",principal,path)[0][0],"400 Bad Request")
            self.assertEqual(self.request(base+foreign,principal,path)[0][0],"403 Forbidden")
            self.assertEqual(self.request("scope=global&mode=concept&turn="+old,principal,path)[0][0],"400 Bad Request")
if __name__=="__main__":unittest.main()

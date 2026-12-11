"""Real local word-segmentation test on independent synthetic dialogue."""
import unittest
import sqlite3
import time
import resource
from rebuild.ma_concept_map import concepts,project,isolated,collect_scoped,communities

DAY=100
DATA=[
 ("a","我喜欢吃橘子和草莓",""),
 ("b","水果适合制作果汁","a"),
 ("c","周末在图书馆阅读小说","b"),
 ("d","钢琴和小提琴都是乐器",""),
 ("e","练习钢琴可以改善演奏技巧","d"),
 ("f","你有什么愿望",""),
 ("g","请问这个怎么样",""),
 ("h","我使用 Python 编写机器人程序",""),
 ("i","电机驱动器连接控制器","h"),
 ("j","朋友在咖啡馆喝咖啡",""),
 ("k","海边的灯塔和日落",""),
 ("l","拍摄海边风景的相机","k"),
]
EVENTS=[dict(id=i,text=t,parent=p,day=DAY-1) for i,t,p in DATA]

class ConceptMapTests(unittest.TestCase):
    def test_readable(self):
        words=concepts("我喜欢吃橘子和草莓")
        self.assertIn("橘子",words)
        self.assertIn("草莓",words)
        self.assertNotIn("我喜",words)
        self.assertNotIn("吃橘",words)
        self.assertNotIn("你有",concepts("你有什么愿望"))
    def test_graph(self):
        g=project(EVENTS,day=DAY)
        labels={n["id"]:n["label"] for n in g["nodes"]}
        self.assertGreaterEqual(len(labels),16)
        self.assertGreaterEqual(len(g["groups"]),3)
        self.assertEqual(sum(c["size"] for c in g["groups"]),len(labels))
        self.assertEqual(g["activation"],[])
        self.assertFalse(g["identity_verified"])
        for e in g["edges"]:
            self.assertIn(e["source"],labels)
            self.assertIn(e["target"],labels)
            self.assertTrue(0<=e["weight"]<=1)
            self.assertNotEqual(e["source"],e["target"])
            self.assertIn(e["kind"],("cooccurrence","concept_transition"))
        self.assertTrue(any(e["kind"]=="concept_transition" for e in g["edges"]))
        self.assertTrue(any(e["kind"]=="cooccurrence" for e in g["edges"]))
    def test_no_fake_cross_session(self):
        g=project([dict(id="a",text="钢琴",parent="",day=DAY),
                   dict(id="b",text="橘子",parent="",day=DAY)],day=DAY)
        self.assertEqual(g["edges"],[])
        self.assertEqual(len(g["groups"]),2)
    def test_budget(self):
        g=project(EVENTS,day=DAY,max_nodes=4,max_edges=3)
        self.assertLessEqual(len(g["nodes"]),4)
        self.assertLessEqual(len(g["edges"]),3)
    def test_edge_types(self):
        for kind in ("cooccurrence","concept_transition"):
            g=project(EVENTS,day=DAY,edge_kind=kind)
            self.assertTrue(g["edges"])
            self.assertTrue(all(e["kind"]==kind for e in g["edges"]))
        g=project(EVENTS,day=DAY,max_edges=4)
        self.assertEqual({e["kind"] for e in g["edges"]},{"cooccurrence","concept_transition"})

    def test_transient_worker(self):
        g=isolated(EVENTS,day=DAY)
        self.assertEqual(g,project(EVENTS,day=DAY))
        self.assertEqual(isolated(EVENTS,day=DAY,python="/no/such/executable")["status"],"concept_unavailable")


    def test_weighted_communities_weak_bridge(self):
        labels=["橘子","草莓","水果","果汁","电机","驱动器","控制器","转速","是"]
        nodes=[dict(id=w,label=w,weight=30 if w=="是" else 5) for w in labels]
        from itertools import combinations
        edges=[dict(source=a,target=b,weight=.8,kind="cooccurrence")
               for cluster in (labels[:4],labels[4:8]) for a,b in combinations(cluster,2)]
        edges.extend(dict(source="是",target=w,weight=.15,kind="cooccurrence") for w in labels[:8])
        groups,membership=communities(nodes,edges,30)
        self.assertEqual(len({membership[w] for w in labels[:4]}),1)
        self.assertEqual(len({membership[w] for w in labels[4:8]}),1)
        self.assertNotEqual(membership["水果"],membership["电机"])
        self.assertNotIn("是",{g["root"] for g in groups if g["size"]>1})
        self.assertEqual(sum(g["size"] for g in groups),len(nodes))
        self.assertEqual((groups,membership),communities(list(reversed(nodes)),list(reversed(edges)),30))
        single,_=communities(nodes,edges,2)
        self.assertEqual(len(single),1)

    def test_group_membership_and_edges(self):
        graph=project(EVENTS,day=DAY)
        nodes={n["id"]:n for n in graph["nodes"]}
        for g in graph["groups"]:
            self.assertEqual(nodes[g["root"]]["group_id"],g["root"])
            self.assertEqual(g["size"],sum(n["group_id"]==g["root"] for n in nodes.values()))
        self.assertEqual(graph["group_method"],"weighted_modularity_v1")
        self.assertEqual(graph["activation"],[])

    def test_empty(self):
        self.assertEqual(project([],day=DAY)["status"],"empty")


class ScopeCoverageTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""
            CREATE TABLE rebuild_sessions(id TEXT,owner TEXT);
            CREATE TABLE rebuild_turns(id TEXT,session TEXT,prompt TEXT,answer TEXT,created REAL,event INT,state TEXT);
            CREATE TABLE rebuild_session_options(session TEXT,deleted_at REAL);
            INSERT INTO rebuild_sessions VALUES
                ('current','owner-a'),('old','owner-a'),('deleted','owner-a'),('foreign','owner-b');
            INSERT INTO rebuild_session_options VALUES('deleted',1);
        """)
        self.db.executemany("INSERT INTO rebuild_turns VALUES(?,?,?,?,?,?,?)",
            [(f"new{i}","current","灯塔 海鸥","",DAY*86400-150+i,i,"done") for i in range(140)]
            +[("old1","old","钢琴 小提琴","",DAY*86400-100000,141,"done"),
              ("deleted1","deleted","火车","",DAY*86400-300,142,"done"),
              ("foreign1","foreign","飞机","",DAY*86400-300,143,"done"),
              ("pending1","current","未完成","",DAY*86400-1,144,"pending")])
        self.db.execute("PRAGMA query_only=ON")
    def tearDown(self):
        self.db.close()
    def test_recent_conversation_does_not_crowd_out_old_session(self):
        global_events,day,coverage=collect_scoped(self.db,"owner-a",now=DAY*86400)
        current,_,local=collect_scoped(self.db,"owner-a",session="current",now=DAY*86400)
        self.assertEqual((coverage["selected_sessions"],coverage["total_sessions"]),(2,2))
        self.assertEqual((coverage["selected_turns"],coverage["total_turns"]),(128,141))
        self.assertFalse(coverage["complete_source_selection"])
        self.assertEqual((local["selected_sessions"],local["total_sessions"]),(1,1))
        self.assertEqual((local["selected_turns"],local["total_turns"]),(128,140))
        self.assertIn("old1:user",{e["id"] for e in global_events})
        self.assertNotIn("old1:user",{e["id"] for e in current})
        self.assertTrue(all(e["id"].startswith(("new","old")) for e in global_events))
        self.assertTrue(all(e["id"].startswith("new") for e in current))
        # Old session must never become the parent of the first recent turn.
        self.assertEqual(next(e for e in global_events if e["id"].startswith("new"))["parent"],"")
        g=project(global_events,day=day)
        l=project(current,day=day)
        self.assertIn("钢琴",{n["label"] for n in g["nodes"]})
        self.assertNotIn("钢琴",{n["label"] for n in l["nodes"]})
    def test_small_owner_and_empty(self):
        events,_,coverage=collect_scoped(self.db,"owner-b",now=DAY*86400)
        self.assertTrue(coverage["complete_source_selection"])
        self.assertEqual([e["id"] for e in events],["foreign1:user"])
        events,_,coverage=collect_scoped(self.db,"absent",now=DAY*86400)
        self.assertEqual(events,[])
        self.assertEqual(coverage["total_sessions"],0)

if __name__=="__main__":
    unittest.main()

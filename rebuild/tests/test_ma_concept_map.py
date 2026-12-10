"""Real local word-segmentation test on independent synthetic dialogue."""
import unittest
import time
import resource
from rebuild.ma_concept_map import concepts,project,isolated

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

    def test_empty(self):
        self.assertEqual(project([],day=DAY)["status"],"empty")

if __name__=="__main__":
    unittest.main()

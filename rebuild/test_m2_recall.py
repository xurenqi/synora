import unittest,os
from unittest.mock import patch
import numpy as np
from rebuild.ma_runtime.m2_recall import DirectedGraph,recall,BUDGET

class Encoder:
    def encode(self,words):return np.eye(len(words),dtype=np.float32)

def fixture():
    rows=[];words={}
    for prefix,cues in (("a",["alpha","relay","goal"]),("b",["beta","relay","goal"])):
        for i,w in enumerate(cues):
            ref=f"{prefix}{i}:user";rows.append(dict(id=ref,parent=f"{prefix}{i-1}:user" if i else "",day=10,text=w));words[ref]=[w]
    return rows,dict(cuesByRow=words,results=[dict(cues=["alpha","beta"])])

class M2Tests(unittest.TestCase):
    def test_direction_and_native_weights(self):
        rows,raw=fixture();g=DirectedGraph(rows,raw,10,"alpha beta")
        self.assertEqual(g.norm_adj["alpha"],[("relay",.7/3)])
        self.assertEqual(g.norm_adj["goal"],[])
        self.assertEqual(g.norm_adj["relay"],[("goal",.7*2/4)])
    def test_recall_and_budget(self):
        rows,raw=fixture()
        scores,d=recall(rows,raw,"alpha beta",10,Encoder(),{r["id"] for r in rows},{"a0:user","b0:user"})
        self.assertTrue(scores);self.assertLessEqual(len(scores),2)
        self.assertGreater(d["events"],0)
        self.assertLessEqual(d["nodes"],48);self.assertLessEqual(d["edges"],2000);self.assertLessEqual(d["steps"],10)
        self.assertTrue(all(ref not in ("a0:user","b0:user") for ref,_ in scores))
    def test_no_independent_source(self):
        rows,raw=fixture();raw["results"][0]["cues"]=["alpha"]
        self.assertEqual(recall(rows,raw,"alpha",10,Encoder(),set(),set())[0],[])
    def test_seed_cap(self):
        rows=[];words={}
        for i in range(40):
            ref=f"{i}:user";rows.append(dict(id=ref,parent="",day=10,text=str(i)));words[ref]=[f"word{i}"]
        raw=dict(cuesByRow=words,results=[dict(cues=[f"word{i}" for i in range(40)])])
        g=DirectedGraph(rows,raw,10," ".join(raw["results"][0]["cues"]))
        self.assertEqual(len(g.seeds),24)
        _,d=recall(rows,raw," ".join(raw["results"][0]["cues"]),10,Encoder(),set(words),set())
        self.assertLessEqual(d["nodes"],48)
    def test_future_rows_excluded(self):
        rows,raw=fixture();rows[2]["day"]=11
        g=DirectedGraph(rows,raw,10,"alpha beta")
        self.assertNotIn("a2:user",g.words)
    def test_no_extra_when_not_eligible(self):
        rows,raw=fixture()
        self.assertEqual(recall(rows,raw,"alpha beta",10,Encoder(),set(),set())[0],[])

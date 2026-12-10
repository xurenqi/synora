"""Synthetic acceptance of the actual Python-to-Node MA integration."""
import os
import unittest
from unittest.mock import patch
from rebuild import ma_persistent as mp
from rebuild.ma_runtime import lexical_adapter as la

class LexicalIntegration(unittest.TestCase):
    def setUp(self):
        self.events=[
            dict(id="a:user",text="新宠物叫绫栩。",parent="",day=1),
            dict(id="a:ai",text="绫栩喜欢桃。",parent="a:user",day=1),
            dict(id="b:user",text="我给绫栩买了玩具。",parent="",day=2),
            dict(id="b:ai",text="绫栩喜欢在院子玩。",parent="b:user",day=2),
            dict(id="c:user",text="我喜欢喝牛奶。",parent="",day=3)]
    def sync(self,mode,state=None,events=None,query="绫栩"):
        with patch.dict(os.environ,{"SYNORA_MA_TOKENIZER":mode}):
            return mp.invoke("sync",state,events=self.events if events is None else events,query=query,day=4,ratings=[])
    def test_upgrade_and_rollback(self):
        old=self.sync("bigram")
        upgraded=self.sync("lexical",old["state"])
        self.assertTrue(upgraded["changed"])
        self.assertEqual(upgraded["result"]["sync"],"reindex")
        st=upgraded["state"]
        self.assertEqual(st["tokenizer"],la.VERSION)
        self.assertEqual(st["rows"],old["state"]["rows"])
        for k in ("dsh","links","ratings","confirmations"):
            self.assertEqual(st[k],old["state"][k])
        self.assertIn("绫栩",st["index"]["words"][1])
        self.assertIn("牛奶",st["index"]["words"][4])
        self.assertTrue(upgraded["result"]["candidates"])
        self.assertIn(upgraded["result"]["candidates"][0]["ref"],{"a:user","a:ai","b:user","b:ai"})
        steady=self.sync("lexical",st)
        self.assertFalse(steady["changed"])
        self.assertEqual(steady["result"]["candidates"],upgraded["result"]["candidates"])
        rollback=self.sync("bigram",st)
        self.assertEqual(rollback["result"]["sync"],"reindex")
        self.assertEqual(rollback["state"]["index"],old["state"]["index"])
        self.assertEqual(rollback["state"]["rows"],st["rows"])
    def test_owner_and_lifecycle(self):
        own=self.sync("lexical")
        other=[dict(id="x:user",text="这里是一台电机。",parent="",day=1)]
        other_out=self.sync("lexical",events=other)
        self.assertFalse(other_out["result"]["candidates"])
        self.assertFalse(any("绫栩" in ws for ws in other_out["state"]["index"]["words"]))
        appended=self.events+[dict(id="d:user",text="今天抱着绫栩去散步。",parent="",day=4)]
        result=self.sync("lexical",own["state"],appended)
        self.assertEqual(len(result["state"]["rows"]),6)
        self.assertEqual(len(result["state"]["index"]["words"]),6)
        deleted=self.sync("lexical",result["state"],events=other)
        self.assertEqual(deleted["result"]["sync"],"rebuild")
        self.assertFalse(deleted["result"]["candidates"])
    def test_first_seen_and_components(self):
        m=la.model([])
        self.assertIn("绫栩",la.cues(m,"绫栩喜欢桃"))
        self.assertIn("牛奶",la.cues(m,"喝牛奶"))
        self.assertEqual(list(m.history),[])
        self.assertLessEqual(len(la.cues(m," ".join(["测试"+str(i) for i in range(80)]))),32)
    def test_confirm_preserves_version(self):
        st=self.sync("lexical")["state"]
        with patch.dict(os.environ,{"SYNORA_MA_TOKENIZER":"lexical"}):
            out=mp.invoke("confirm",st,ref="a:ai",receipt="synthetic")
        if out["changed"]:
            self.assertEqual(out["state"]["tokenizer"],la.VERSION)
            self.assertEqual(out["state"]["index"],st["index"])

if __name__=="__main__":
    unittest.main()

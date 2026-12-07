import unittest
import tempfile
from pathlib import Path
from ma import MA

class TestMA(unittest.TestCase):
    def setUp(self):
        self.m=MA(half_life=100)
        self.m.observe('a','bridge','rain cake',0)
        self.m.observe('a','old','cake candle',0)
        self.m.observe('b','private','rain umbrella',0)
    def tearDown(self): self.m.db.close()
    def test_indirect(self):
        self.assertIn('old',[r['ref'] for r in self.m.activate('a','rain',0)])
        self.assertNotIn('old',[r['ref'] for r in self.m.activate('a','rain',0,mode='direct')])
    def test_isolation(self):
        self.assertNotIn('private',[r['ref'] for r in self.m.activate('a','rain',0)])
        self.assertEqual(self.m.activate('c','rain',0),[])
    def test_no_recall_learning(self):
        before=list(self.m.db.iterdump()); self.m.activate('a','rain',0)
        self.assertEqual(before,list(self.m.db.iterdump()))
    def test_duplicate(self):
        self.assertFalse(self.m.observe('a','bridge','other',1))
        self.assertEqual(self.m.activate('a','other',1),[])
    def test_learning_decay(self):
        self.m.observe('a','repeat','rain cake',100)
        w=dict(self.m.neighbors('a','c:rain',100))['c:cake']
        self.assertAlmostEqual(w,1.5)
        self.assertAlmostEqual(dict(self.m.neighbors('a','c:rain',200))['c:cake'],.75)
    def test_feedback(self):
        self.m.correct('a','rain','old',False)
        self.assertNotIn('old',[r['ref'] for r in self.m.activate('a','rain',0)])
        with self.assertRaises(ValueError): self.m.correct('a','rain','private',True)
    def test_exclusion(self):
        self.assertNotIn('bridge',[r['ref'] for r in self.m.activate('a','rain',0,exclude=['bridge'])])
    def test_bounds(self):
        self.assertEqual(self.m.activate('a','rain',0,max_nodes=1),[])
        self.assertEqual(self.m.activate('a','unknown',0),[])
    def test_persistence(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'ma.db'; m=MA(p); m.observe('a','one','rain cake',0); m.db.close()
            m=MA(p); self.assertEqual(m.activate('a','rain',0)[0]['ref'],'one'); m.db.close()

if __name__=='__main__': unittest.main()

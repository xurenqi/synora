import unittest
from quality import QualityMA

DATA = ['rain cake common','cake candle','game raid common','raid dragon',
        'tea book common','tea music','garden flower common','flower gift',
        'common train','common ticket','common desk','common pen']
CASES = [('rain',{'0','1'}),('rain common',{'0','1'}),('game',{'2','3'}),
         ('garden',{'6','7'}),('common',set()),('unknown',set()),
         ('tea',{'4','5'}),('cake',{'0','1'})]

def fixture():
    m=QualityMA(half_life=100)
    for i,t in enumerate(DATA): m.observe('a',str(i),t,0)
    return m

def evaluate():
    m=fixture()
    for mode in ('direct','ripple','ma','quality'):
        tp=fp=fn=exact=0
        for q,expected in CASES:
            actual={r['ref'] for r in m.activate('a',q,0,mode=mode)}
            tp+=len(actual&expected); fp+=len(actual-expected); fn+=len(expected-actual)
            exact+=actual==expected
        print(mode,dict(tp=tp,fp=fp,fn=fn,exact=exact))
    m.db.close()

class QualityTests(unittest.TestCase):
    def setUp(self): self.m=fixture()
    def tearDown(self): self.m.db.close()
    def refs(self,q,**kwargs): return {r['ref'] for r in self.m.activate('a',q,0,**kwargs)}
    def test_indirect(self): self.assertEqual(self.refs('rain'),{'0','1'})
    def test_hub(self): self.assertEqual(self.refs('rain common'),{'0','1'})
    def test_abstain(self): self.assertEqual(self.refs('common'),set())
    def test_unknown(self): self.assertEqual(self.refs('unknown'),set())
    def test_owner(self):
        self.m.observe('b','secret','rain cake',0)
        self.assertNotIn('secret',self.refs('rain'))
    def test_no_learning(self):
        before=list(self.m.db.iterdump()); self.refs('rain')
        self.assertEqual(before,list(self.m.db.iterdump()))
    def test_weak(self): self.assertEqual(self.m.activate('a','rain',1000),[])
    def test_correction(self):
        self.m.correct('a','rain','1',False)
        self.assertEqual(self.refs('rain'),{'0'})
    def test_exclude(self): self.assertEqual(self.refs('rain',exclude=['0']),{'1'})
    def test_bound(self): self.assertEqual(self.refs('rain',max_nodes=1),set())
    def test_path(self):
        row=next(r for r in self.m.activate('a','rain',0) if r['ref']=='1')
        self.assertEqual(row['path'],['c:rain','c:cake','m:1'])
    def test_cases(self):
        for q,expected in CASES:
            with self.subTest(q=q): self.assertEqual(self.refs(q),expected)

if __name__=='__main__':
    evaluate()
    unittest.main()

import random
import unittest
from contextual import ContextMA, fisher_upper


def fixture():
    m=ContextMA()
    for i in range(8):
        for ctx,target,control in [('home','cake','ticket'),('travel','ticket','cake')]:
            m.observe('a',f'{ctx}r{i}',ctx,'rain',{target})
            m.observe('a',f'{ctx}c{i}',ctx,'other',{control})
    return m


CANDIDATES=[('a','cake-old',{'cake'}),('a','ticket-old',{'ticket'}),
            ('a','cue-original',{'rain'}),('a','unrelated',{'spoon'}),
            ('b','private',{'cake'})]


class TestContext(unittest.TestCase):
    def test_context(self):
        m=fixture()
        self.assertEqual(set(m.predict('a','home','rain')),{'cake'})
        self.assertEqual(set(m.predict('a','travel','rain')),{'ticket'})
    def test_pooling(self):
        self.assertEqual(fixture().predict('a','home','rain',pooled=True),{})
    def test_singleton(self):
        m=fixture(); m.observe('a','one','home','volcano',{'spoon'})
        self.assertEqual(m.predict('a','home','volcano'),{})
    def test_unknown_context(self):
        self.assertEqual(fixture().predict('a','unknown','rain'),{})
    def test_no_control(self):
        m=ContextMA()
        for i in range(10):m.observe('a',str(i),'home','rain',{'cake'})
        self.assertEqual(m.predict('a','home','rain'),{})
    def test_replay(self):
        m=fixture()
        self.assertFalse(m.observe('a','homer0','home','rain',{'cake'}))
        self.assertRaises(ValueError,m.observe,'a','homer0','home','rain',{'ticket'})
    def test_readonly(self):
        m=fixture();before=repr((m.rows,m.groups))
        m.recall('a','home','rain',CANDIDATES)
        self.assertEqual(before,repr((m.rows,m.groups)))
    def test_isolation(self):
        m=fixture(); self.assertEqual(m.predict('b','home','rain'),{})
        self.assertEqual([r[0] for r in m.recall('a','home','rain',CANDIDATES)],['cake-old'])
    def test_exclusion(self):
        self.assertEqual(fixture().recall('a','home','rain',CANDIDATES,exclude=['cake-old']),[])
    def test_fisher(self):
        self.assertAlmostEqual(fisher_upper(8,0,0,8),1/12870)
        self.assertEqual(fisher_upper(0,8,8,0),1.0)
    def test_common(self):
        m=ContextMA()
        for i in range(8):
            m.observe('a',f'r{i}','home','rain',{'cake','common'})
            m.observe('a',f'c{i}','home','other',{'ticket','common'})
        self.assertEqual(set(m.predict('a','home','rain')),{'cake'})


def evaluate(trials=200):
    """Fixed-seed simulated data; independent datasets per trial."""
    rng=random.Random(20261208)
    out={"null_any":0,"signal_target":0,"signal_extra":0,
         "pooled_target":0,"context_target":0,"context_wrong":0}
    for t in range(trials):
        null=ContextMA(); signal=ContextMA(); mixed=ContextMA()
        for i in range(40):
            cue='rain' if i<20 else 'other'
            for model,prob in ((null,.5),(signal,.8 if cue=='rain' else .2)):
                targets={f'n{j}' for j in range(5) if rng.random()<.3}
                if rng.random()<prob:targets.add('cake')
                targets.add('common')
                model.observe('a',str(i),'home',cue,targets)
            for ctx in ('home','travel'):
                expected='cake' if (ctx=='home')==(cue=='rain') else 'ticket'
                target=expected if rng.random()<.8 else ('ticket' if expected=='cake' else 'cake')
                mixed.observe('a',ctx+str(i),ctx,cue,{target,'common'})
        p=null.predict('a','home','rain');out['null_any']+=bool(p)
        p=signal.predict('a','home','rain');out['signal_target']+='cake' in p;out['signal_extra']+=bool(set(p)-{'cake'})
        for ctx,target in [('home','cake'),('travel','ticket')]:
            p=mixed.predict('a',ctx,'rain')
            out['context_target']+=target in p;out['context_wrong']+=bool(set(p)-{target})
            out['pooled_target']+=target in mixed.predict('a',ctx,'rain',pooled=True)
    return out


if __name__=='__main__':
    print(evaluate(),flush=True)
    unittest.main(verbosity=2)

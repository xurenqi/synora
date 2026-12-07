import random
import unittest
from contextual import ContextMA
from dual import DualMA


def query(rng):
    return {f'{d}:{rng.randrange(200)}' for d in ('place','object','activity')}


def fixture():
    rng=random.Random(601)
    candidates=[('a',f'e{i:03}',query(rng)) for i in range(200)]
    candidates += [('a','habit-cake',{'habit:cake'}),('a','habit-ticket',{'habit:ticket'}),
                   ('a','literal',{'place:999'}),('b','private',{'place:999','object:999'})]
    p=ContextMA()
    for i in range(12):
        for ctx,target in [('home','habit:cake'),('travel','habit:ticket')]:
            p.observe('a',f'{ctx}r{i}',ctx,'rain',{target})
            p.observe('a',f'{ctx}c{i}',ctx,'other',{'neutral:other'})
        for ctx in ('home','travel'):
            p.observe('a',f'{ctx}m{i}',ctx,'mist',{'habit:cake' if i%2 else 'habit:ticket'})
    m=DualMA('a',candidates,p)
    null_rng=random.Random(602)
    m.calibrate((('home','mist' if i%2 else 'unknown',query(null_rng)) for i in range(999)))
    return m


def evaluate():
    m=fixture(); rng=random.Random(603)
    # Each channel ablation uses the same global error budget.
    out={mode:{'episode':0,'regular':0,'both':0,'null_any':0,'extra':0}
         for mode in ('episode','regular','dual')}
    for i in range(200):
        ref=f'e{i:03}'; ctx='home' if i%2 else 'travel'
        habit='habit-cake' if ctx=='home' else 'habit-ticket'
        for mode,channels in [('episode',(0,)),('regular',(1,)),('dual',(0,1))]:
            for key,cue,features,expected in [
                ('episode','unknown',m.rows[ref],{ref}),
                ('regular','rain',set(),{habit}),
                ('both','rain',m.rows[ref],{ref,habit})]:
                got={r['ref'] for r in m.activate(ctx,cue,features,channels=channels)}
                out[mode][key]+=expected<=got
                out[mode]['extra']+=len(got-expected)
    for i in range(400):
        f=query(rng)
        for mode,channels in [('episode',(0,)),('regular',(1,)),('dual',(0,1))]:
            out[mode]['null_any']+=bool(m.activate('home','mist' if i%2 else 'unknown',f,channels=channels))
    return out


class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.m=fixture()
    def refs(self,ctx,cue,features,**kwargs):
        return {r['ref'] for r in self.m.activate(ctx,cue,features,**kwargs)}
    def test_single_episode(self): self.assertIn('e000',self.refs('home','unknown',self.m.rows['e000']))
    def test_regular(self): self.assertEqual(self.refs('home','rain',set()),{'habit-cake'})
    def test_context(self): self.assertEqual(self.refs('travel','rain',set()),{'habit-ticket'})
    def test_both(self): self.assertTrue({'e000','habit-cake'}<=self.refs('home','rain',self.m.rows['e000']))
    def test_single_dimension(self): self.assertEqual(self.refs('home','unknown',{'place:999'}),set())
    def test_unknown(self): self.assertEqual(self.refs('home','unknown',set()),set())
    def test_owner(self): self.assertNotIn('private',self.m.rows)
    def test_exclusion(self): self.assertNotIn('e000',self.refs('home','unknown',self.m.rows['e000'],exclude=['e000']))
    def test_readonly(self):
        before=repr((self.m.rows,self.m.null,self.m.predictor.rows));self.refs('home','rain',self.m.rows['e000']);self.assertEqual(before,repr((self.m.rows,self.m.null,self.m.predictor.rows)))
    def test_conflict_budget(self): self.assertEqual(len(self.refs('home','rain',self.m.rows['e000'],limit=1)),1)
    def test_calibration_required(self):
        m=DualMA('a',[],ContextMA());self.assertRaises(ValueError,m.activate,'home','rain',set())
        self.assertRaises(ValueError,m.calibrate,[])
    def test_duplicate(self): self.assertRaises(ValueError,DualMA,'a',[('a','x',[]),('a','x',[])],ContextMA())


def stress():
    m=fixture(); partial=extra=single=priority=0
    for i in range(200):
        ref=f'e{i:03}'; features=sorted(m.rows[ref])
        rows=m.activate('home','unknown',features[:2])
        partial+=any(r['ref']==ref for r in rows)
        extra+=sum(r['ref']!=ref for r in rows)
        single+=bool(m.activate('home','unknown',features[:1]))
        rows=m.activate('home','rain',features,limit=1)
        priority+=rows[0]['ref']==ref
    rng=random.Random(605); shifted=0
    for i in range(400):
        features={f'{d}:{rng.randrange(20)}' for d in ('place','object','activity')}
        shifted+=bool(m.activate('home','unknown',features))
    return dict(partial_hit=partial,partial_extra=extra,single_any=single,
                limit1_episode_wins=priority,shifted_null_any=shifted)


if __name__=='__main__':
    print(evaluate(),flush=True)
    print(stress(),flush=True)
    unittest.main(verbosity=2)

import math
import unittest
from algorithms import run_m2_coupled, run_b0_sparse
from directed_bridge import DirectedMA, prepare, run

FROZEN = dict(delta=.5, eta=.38, gamma=.65, beta=.03, theta=.0015, t_max=12, tau_syn=.78)


def packet(edges, seeds=('a','b'), candidates=('x','y','z','trap')):
    nodes = sorted(set(seeds) | set(candidates) | {n for a,b,_ in edges for n in (a,b)})
    return dict(schema=1, nodes=[dict(node=n,idf=1.,df=1) for n in nodes],
                edges=[dict(source=a,target=b,weight=w) for a,b,w in edges],
                seeds=[dict(node=s,weight=1/len(seeds)) for s in seeds],
                candidates=[dict(ref=n,terms=[n]) for n in candidates])


class Tests(unittest.TestCase):
    def setUp(self):
        self.p = packet([('a','x',.4),('b','x',.4),('x','y',.5),('y','z',.5),('x','x',.1)])
    def test_directed(self):
        g = DirectedMA(self.p)
        self.assertEqual(dict(g.norm_adj['a']),{'x':.4})
        self.assertNotIn('a',dict(g.norm_adj['x']))
        self.assertEqual(dict(g.norm_adj['x'])['x'],.1)
    def test_no_double_idf(self):
        self.p['nodes'][0]['idf']=99.
        s,_,_=prepare(self.p,[dict(value='a',weight=.2,family=0),dict(value='b',weight=.6,family=1)])
        self.assertAlmostEqual(dict(s)['a'],.25)
    def test_family(self):
        c=[dict(value='a',weight=.5,family=0),dict(value='b',weight=.5,family=0)]
        _,r,_=run(self.p,c,**FROZEN)
        _,s,_=run(self.p,c,**dict(FROZEN,gamma=0))
        self.assertEqual(r.resonance_events,0)
        self.assertEqual(r.scores,s.scores)
    def test_independent(self):
        _,r,_=run(self.p,**FROZEN)
        _,s,_=run(self.p,**dict(FROZEN,gamma=0))
        self.assertGreater(r.resonance_events,0)
        self.assertGreater(r.scores['z'],s.scores.get('z',0.))
    def test_family_budget(self):
        c=[dict(value='a',weight=.2,family=1),dict(value='a',weight=.3,family=2),dict(value='b',weight=.4,family=2)]
        s,f,_=prepare(self.p,c,'raw')
        self.assertAlmostEqual(sum(dict(s).values()),.4)
        self.assertAlmostEqual(dict(s)['a']/dict(s)['b'],.3/.4)
        old,_,_=prepare(self.p,c,'raw',candidate_weights='budgeted')
        self.assertEqual(dict(old),{'a':.3,'b':.4})
        self.assertEqual(f['a'],f['b'])
    def test_raw_family_cap(self):
        # Actual current export: each candidate retains its original weight.
        c=[dict(value='a',weight=.6,family=1),dict(value='b',weight=.6,family=1),dict(value='x',weight=.6,family=2)]
        s,_,_=prepare(self.p,c)
        self.assertAlmostEqual(dict(s)['a']+dict(s)['b'],.5)
        self.assertAlmostEqual(dict(s)['x'],.5)
        s,_,_=prepare(self.p,c,'raw')
        self.assertAlmostEqual(dict(s)['a']+dict(s)['b'],.6)
    def test_unknown_alias_bridge(self):
        c=[dict(value='a',weight=.5,family=0),dict(value='missing',weight=.7,family=0),dict(value='missing',weight=.7,family=1),dict(value='b',weight=.5,family=1)]
        s,f,u=prepare(self.p,c,'raw')
        self.assertEqual(f['a'],f['b'])
        self.assertEqual(u,['missing'])
        self.assertAlmostEqual(sum(dict(s).values()),.5)
    def test_family_order(self):
        c=[dict(value='a',weight=.2,family=1),dict(value='b',weight=.6,family=2),dict(value='a',weight=.3,family=2)]
        a,_,_=prepare(self.p,c,'raw')
        b,_,_=prepare(self.p,list(reversed(c)),'raw')
        for k,v in a:self.assertAlmostEqual(v,dict(b)[k])
    def test_bad_contract(self):
        with self.assertRaises(ValueError):prepare(self.p,candidate_weights='other')
    def test_typed_label_identity(self):
        tag='@label:["date","2027-01-01"]'
        self.p['nodes'].append(dict(node=tag,idf=1.,df=1))
        candidates=[dict(node=tag,value='2027-01-01',weight=.9,family=0),dict(node='a',value='a',weight=.6,family=0)]
        seeds,f,unknown=prepare(self.p,candidates,'raw')
        self.assertEqual(set(dict(seeds)),{tag,'a'})
        self.assertEqual(f[tag],f['a'])
        self.assertAlmostEqual(sum(dict(seeds).values()),.9)
        self.assertEqual(unknown,[])
    def test_date_role_identity(self):
        a='@label:["date","2027-01-01"]'; b='@label:["message-date","2027-01-01"]'
        self.p['nodes'].extend(dict(node=x,idf=1.,df=1) for x in (a,b))
        for tag in (a,b):
            seeds,_,unknown=prepare(self.p,[dict(node=tag,value='2027-01-01',weight=.9,family=0)])
            self.assertEqual(seeds,[(tag,1.)]); self.assertEqual(unknown,[])
    def test_unknown(self):
        p,r,u=run(self.p,[dict(value='unknown',weight=.8,family=1)],**FROZEN)
        self.assertEqual((p,r.resonance_events,u),([],0,['unknown']))
    def test_gram(self):
        g=DirectedMA(self.p,{'a':0,'b':1},{('a','b'):.9})
        _,w,_,d=g.compute_gram_and_init([('a',.5),('b',.5)])
        self.assertAlmostEqual(d[0][1],.1)
        self.assertAlmostEqual(w[0],.5/1.81)
        g.families={'a':0,'b':0}
        _,w,_,d=g.compute_gram_and_init([('a',.5),('b',.5)])
        self.assertEqual((w,d[0][1]),([.5,.5],0.))
    def test_scalar_parity(self):
        s,f,_=prepare(self.p)
        g=DirectedMA(self.p,f)
        a=run_m2_coupled(g,s,**dict(FROZEN,gamma=0))
        b=run_b0_sparse(g,s,**{k:v for k,v in FROZEN.items() if k!='gamma'})
        self.assertEqual(a.scores.keys(),b.scores.keys())
        for k in a.scores:self.assertAlmostEqual(a.scores[k],b.scores[k],places=12)
    def test_bad_edges(self):
        for edge in [dict(source='a',target='b',weight=.5),dict(source='b',target='x',weight=.1),dict(source='a',target='none',weight=.1),dict(source='x',target='x',weight=float('nan'))]:
            p=dict(self.p,edges=self.p['edges']+[edge])
            with self.assertRaises(ValueError):DirectedMA(p)

if __name__=='__main__':unittest.main(verbosity=2)

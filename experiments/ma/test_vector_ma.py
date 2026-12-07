import pickle
import unittest
import numpy as np
from vector_ma import VectorMA

V=np.eye(8)

def build(swap=False, bridge=False):
    m=VectorMA(8,half_life=4.)
    m.observe('old-a',V[2],0)
    m.observe('old-b',V[3],0)
    for i in range(4):
        for j in range(2):
            r=f'{i}-{j}'
            m.observe(r+'-cue',V[j],i+1)
            m.observe(r+'-reply',V[4] if bridge and j==0 else V[2+(1-j if swap else j)],i+1,previous=r+'-cue')
    if bridge:
        for i in range(4):
            m.observe(f'bridge-{i}',V[4],i+1)
            m.observe(f'bridge-next-{i}',V[2],i+1,previous=f'bridge-{i}')
    return m

class Tests(unittest.TestCase):
    def test_order(self):
        for swap in (False,True):
            m=build(swap)
            got=m.activate(V[0],4,hops=1,exclude=[r for r in m.rows if not r.startswith('old')])
            self.assertEqual(got[0][0],'old-b' if swap else 'old-a')
    def test_nearby_vector(self):
        m=build(); got=m.activate(.9*V[0]+.2*V[7],4,hops=1,exclude=[r for r in m.rows if not r.startswith('old')]);self.assertEqual(got[0][0],'old-a')
    def test_null(self): self.assertEqual(build().activate(V[7],4),[])
    def test_readonly(self):
        m=build();b=pickle.dumps(m);m.activate(V[0],4);self.assertEqual(b,pickle.dumps(m))
    def test_replay(self):
        m=build();b=pickle.dumps(m);self.assertFalse(m.observe('0-0-reply',V[2],1,previous='0-0-cue'));self.assertRaises(ValueError,m.observe,'0-0-reply',V[3],1,previous='0-0-cue');self.assertEqual(b,pickle.dumps(m))
    def test_invalid(self):
        m=build();b=pickle.dumps(m);self.assertRaises(ValueError,m.observe,'x',V[0],1,previous='missing');self.assertEqual(b,pickle.dumps(m))
    def test_decay(self):
        m=build();self.assertTrue(m.activate(V[0],4,limit=20));self.assertEqual(m.activate(V[0],100,limit=20),[]);self.assertIn('old-a',m.rows)
    def test_full_competition(self):
        m=build();self.assertEqual(m.activate(V[0],4,limit=1),[])
        self.assertIn('old-a',[r for r,s in m.activate(V[0],4,limit=20)])
    def test_bridge(self):
        m=build(bridge=True);exc=[r for r in m.rows if r!='old-a'];self.assertEqual(m.activate(V[0],4,hops=1,exclude=exc),[]);self.assertEqual(m.activate(V[0],4,hops=2,exclude=exc)[0][0],'old-a')
    def test_background(self):
        m=VectorMA(8);m.observe('a',V[0],0);m.observe('b',V[2],0,previous='a');m.observe('c',V[0],0);m.observe('d',V[2],0,previous='c');self.assertEqual(m.activate(V[0],0),[])

if __name__=='__main__': unittest.main(verbosity=2)

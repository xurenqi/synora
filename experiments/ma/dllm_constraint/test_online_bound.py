import unittest
from .online_bound import coherent_purity
class Coherence(unittest.TestCase):
 def test_cross_origin_and_scaling(self):
  D=[[0.,1.],[1.,0.]]
  for scale in (1e-8,1.,1e8):
   separated={"a":[scale,0.],"b":[0.,scale]}
   self.assertEqual(coherent_purity(separated,{},D,2*scale),0.)
   self.assertAlmostEqual(coherent_purity(separated,{"a":"x","b":"x"},D,2*scale),.5)
   self.assertAlmostEqual(coherent_purity({"a":[scale,scale]}, {},D,2*scale),.5)
   self.assertEqual(coherent_purity({None:[scale,scale]}, {},D,2*scale),0.)
 def test_partial_overlap(self):
  D=[[0.,1.],[1.,0.]]
  self.assertAlmostEqual(coherent_purity({"a":[1.,1.],"b":[1.,0.]},{},D,3.),2/9)
if __name__=="__main__":unittest.main()

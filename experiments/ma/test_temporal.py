import random
import unittest
from temporal import TemporalMA


def fixture(seed, swap=False):
    rng = random.Random(seed)
    # Counterbalanced identities and unrelated transitions; same rows in A/B.
    m = TemporalMA()
    for i in range(8):
        group = [('q'+str(i), {'rain'}), ('x'+str(i), {'cake'}),
                 ('r'+str(i), {'train'}), ('y'+str(i), {'ticket'})]
        if swap:
            group[1], group[3] = group[3], group[1]
        # Order of separate episodes varies, within-pair direction fixed.
        pairs = [group[:2], group[2:]]
        rng.shuffle(pairs)
        for j, pair in enumerate(pairs):
            m.observe('a', (i,j), pair)
    # Common background, unrelated to target, increases marginal support.
    for i in range(24):
        m.observe('a', ('noise',i), [('n'+str(i), {'common'}),
                                   ('z'+str(i), {'noise'+str(i%4)})])
    return m


def candidates(seed):
    rng = random.Random(seed)
    # Held-out candidate IDs, no training-source identity reuse.
    rows = [('rain-original', {'rain'}), ('train-original', {'train'}),
            ('old-cake', {'cake'}), ('old-ticket', {'ticket'})]
    rows += [('d'+str(i), {'noise'+str(i%4), 'common'}) for i in range(24)]
    rng.shuffle(rows)
    return rows


def evaluate():
    results = {k: [0,0,0] for k in ('lexical','temporal')}
    for seed in range(20):
        rows = candidates(seed)
        for swap in (False, True):
            m = fixture(seed,swap)
            for q, target in [('rain', 'old-ticket' if swap else 'old-cake'),
                              ('train', 'old-cake' if swap else 'old-ticket')]:
                for mode in results:
                    refs = [r for r,_ in m.recall('a',{q},rows,mode=mode)]
                    results[mode][0] += bool(refs and refs[0]==target)
                    results[mode][1] += target in refs
                    results[mode][2] += len(set(refs)-{target,q+'-original'})
    return results


class Tests(unittest.TestCase):
    def test_swap(self):
        for swap, target in [(False,'old-cake'),(True,'old-ticket')]:
            m = fixture(0,swap)
            self.assertEqual(m.recall('a',{'rain'},candidates(1))[0][0],target)
    def test_counts_invariant(self):
        a,b=fixture(0),fixture(0,True)
        self.assertEqual(a.prior,b.prior)
        self.assertEqual(a.total,b.total)
    def test_lexical_invariant(self):
        a,b=fixture(0),fixture(0,True)
        self.assertEqual(a.recall('a',{'rain'},candidates(0),mode='lexical'),b.recall('a',{'rain'},candidates(0),mode='lexical'))
    def test_unknown(self):
        self.assertEqual(fixture(0).recall('a',{'unknown'},candidates(0)),[])
    def test_owner(self):
        self.assertEqual(fixture(0).predict('b',{'rain'}),{})
    def test_no_cross_segment(self):
        m=TemporalMA();m.observe('a','one',[('1',{'rain'})]);m.observe('a','two',[('2',{'cake'})]);self.assertEqual(m.predict('a',{'rain'}),{})
    def test_replay(self):
        m=TemporalMA();r=[('1',{'rain'}),('2',{'cake'})];self.assertTrue(m.observe('a','s',r));self.assertFalse(m.observe('a','s',r));self.assertRaises(ValueError,m.observe,'a','s',r[::-1])
    def test_overlap(self):
        m=TemporalMA();m.observe('a','s',[('1',{'rain'})]);self.assertRaises(ValueError,m.observe,'a','t',[('1',{'cake'})])
    def test_readonly(self):
        m=fixture(0);before=repr((m.count,m.total,m.prior,m.segments));m.recall('a',{'rain'},candidates(0));self.assertEqual(before,repr((m.count,m.total,m.prior,m.segments)))
    def test_exclusion(self):
        self.assertNotIn('old-cake',[r for r,_ in fixture(0).recall('a',{'rain'},candidates(0),exclude=['old-cake'])])
    def test_rare_support(self):
        m=TemporalMA();m.observe('a','s',[('1',{'rain'}),('2',{'cake'})]);self.assertEqual(m.predict('a',{'rain'})['cake'],0)


if __name__ == '__main__':
    print(evaluate(), flush=True)
    unittest.main(verbosity=2)

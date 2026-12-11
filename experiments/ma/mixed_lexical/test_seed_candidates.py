from datetime import datetime,timezone,timedelta
from types import SimpleNamespace
import re
import unittest
from seed_candidates import propose,PhraseCache

class SeedTests(unittest.TestCase):
    def setUp(self):
        self.cache=PhraseCache()
        self.ref=datetime(2027,1,2,12,tzinfo=timezone(timedelta(hours=8)))
        self.history=['I use Silver Orbit Engine daily','We test Silver Orbit Engine here','Try Silver Orbit Engine again','Silver Orbit Engine works','Project Silver Orbit Engine is new','The orbit model works','Silver spoon','Engine temperature']
        self.index=SimpleNamespace(n=100,df={'明天':95,'系统':99,'普通':95,'quartz':1,'voltage':2,'3.12':5,'filler':99})
    def q(self,s,limit=32):
        # Deliberate MA stub: integration with production cut remains separate.
        def lexical(t):
            for m in re.finditer(r'明天|系统|普通|[A-Za-z0-9]+',t):
                yield *m.span(),m.group().lower()
        rows,errors=propose(s,self.ref,self.history,self.cache,lexical,self.index,limit)
        self.assertFalse(set(errors)-{'jionlp'},errors)
        for x in rows:self.assertEqual(s[x.start:x.end],x.raw)
        return rows
    def test_date(self):
        for s in ['2028年2月29日','2028/02/29','2028-02-29']:
            self.assertTrue(any(x.kind=='date' and x.value=='2028-02-29' for x in self.q(s)))
    def test_invalid(self):
        self.assertFalse(any(x.kind=='date' for x in self.q('2027年2月29日')))
        self.assertFalse(any(x.kind=='time' for x in self.q('25:99')))
        self.assertFalse(any(x.kind=='date' for x in self.q('2028-13-01')))
    def test_time(self):
        self.assertTrue(any(x.kind=='time' and x.value=='08:05:00' for x in self.q('会议08:05')))
    def test_relative(self):
        r=self.q('明天会议几点 系统'); t=next(x for x in r if x.kind=='relative-cue'); s=next(x for x in r if x.value=='系统'); self.assertGreater(t.specificity,s.specificity)
    def test_ambiguity(self):
        for text,winner in [('Python 3.12','version'),('电压3.12V','number')]:
            r=[x for x in self.q(text) if x.raw=='3.12' and x.kind in ('version','number')]; self.assertEqual(len(r),2); self.assertEqual(max(r,key=lambda x:x.weight).kind,winner); self.assertEqual(len({x.family for x in r}),1)
    def test_ip(self):
        r=[x for x in self.q('10.7.2.1') if x.raw=='10.7.2.1'];self.assertEqual(max(r,key=lambda x:x.weight).kind,'ip')
    def test_phrase(self):
        for s in ['使用Silver   Orbit Engine开发','Silver\tOrbit\u00a0Engine']:
            self.assertTrue(any(x.value=='silver orbit engine' for x in self.q(s)))
        self.assertFalse(any(x.value=='silver orbit engine' for x in self.q('Silver, Orbit Engine')))
    def test_cache(self):
        self.q('Silver Orbit Engine'); self.q('Quartz'); self.assertEqual(self.cache.builds,1)
        self.history.append('new document');self.q('Quartz');self.assertEqual(self.cache.builds,1)
        self.history.extend('added '+str(i) for i in range(7));self.q('Quartz');self.assertEqual(self.cache.builds,2)
        self.history.pop(0); self.q('Quartz');self.assertEqual(self.cache.builds,3)
    def test_sliding_cache(self):
        history=['document '+str(i) for i in range(64)]
        c=PhraseCache(); c.get(history)
        for i in range(1,8): c.get(history[i:]+['new '+str(j) for j in range(i)],append_only=True)
        self.assertEqual(c.builds,1)
        c.get(history[8:]+['new '+str(j) for j in range(8)],append_only=True); self.assertEqual(c.builds,2)
        c.invalidate(); c.get(history); self.assertEqual(c.builds,3)
    def test_long(self):
        # 70 unique ordinary words ahead of high-IDF cue.
        for i in range(70):self.index.df['filler'+str(i)]=99
        r=self.q(' '.join('filler'+str(i) for i in range(70))+' quartz',8)
        self.assertTrue(any(x.value=='quartz' for x in r))
        self.assertLessEqual(len(r),8)
    def test_budget(self):
        r=self.q('Python 3.12 Python 3.12'); self.assertEqual(len([x for x in r if x.kind=='version']),1)
        for family in {x.family for x in r}:
            xs=[x for x in r if x.family==family];self.assertLessEqual(sum(x.weight for x in xs),max(x.confidence*x.specificity for x in xs)+1e-9)
    def test_sources(self):
        r=self.q('quartz C++ C#'); self.assertTrue(any(x.value=='quartz' and x.sources==('ma','nltk') for x in r));self.assertTrue(any(x.value=='c#' and x.kind=='identifier' for x in r))
if __name__=='__main__':unittest.main(verbosity=2)

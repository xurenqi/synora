"""Independent provider: reuse NLTK and Gensim, preserving source spans."""
import re
from itertools import chain

HAN = re.compile(r'[\u3400-\u9fff]+')
WORD = r'[A-Za-z][A-Za-z0-9]*'
RUN = re.compile(WORD + r'(?:[^\S\r\n]+' + WORD + r')*')

def english_tokens(text):
    from nltk.tokenize import TreebankWordTokenizer
    t = TreebankWordTokenizer()
    start = 0
    for m in chain(HAN.finditer(text), [None]):
        end = m.start() if m else len(text)
        for a,b in t.span_tokenize(text[start:end]):
            raw = text[start+a:start+b]
            if re.search('[A-Za-z]', raw):
                yield start+a,start+b,raw.casefold()
        if m: start = m.end()

def runs(text):
    for r in RUN.finditer(text):
        yield [(r.start()+m.start(),r.start()+m.end(),m.group().casefold())
               for m in re.finditer(WORD,r.group())]

def phrase_candidates(text, history):
    from gensim.models.phrases import Phrases
    docs = [[w for _,_,w in r] for s in list(history)[-64:] for r in runs(s[:2048])]
    if not docs: return
    p1=Phrases(docs,min_count=2,threshold=.15,scoring='npmi').freeze()
    p2=Phrases([p1[d] for d in docs],min_count=2,threshold=.15,scoring='npmi').freeze()
    for r in runs(text):
        words=[w for _,_,w in r]
        for output in (p1[words],p2[p1[words]]):
            i=0
            for w in output:
                parts=w.split('_'); j=i+len(parts)
                if parts != words[i:j]: break
                if j-i>1: yield r[i][0],r[j-1][1],' '.join(parts)
                i=j

def selftest():
    history=['I use Open Neural Memory today','We build Open Neural Memory here','Try Open Neural Memory again','Open Neural Memory works','Project Open Neural Memory is new','The neural network works','Open a file','Memory usage is low']
    tests=[('我用Open   Neural Memory开发',True),('Open, Neural Memory',False),('Open\nNeural Memory',False),('Neural network',False),('Open\tNeural\u00a0Memory',True)]
    for s,want in tests:
        c=set(phrase_candidates(s,history)); got=any(v=='open neural memory' for _,_,v in c)
        assert got==want,(s,c)
        assert all(' '.join(s[a:b].casefold().split())==v for a,b,v in c)
        print(repr(s),sorted(c))
    s='我用C++和Node.js开发'; c=list(english_tokens(s)); print(repr(s),c)
    assert [v for _,_,v in c]==['c++','node.js']
    s='English   text\twith\u00a0spaces'; c=list(english_tokens(s)); assert [v for _,_,v in c]==['english','text','with','spaces']
    print('7 cases passed')
if __name__=='__main__': selftest()

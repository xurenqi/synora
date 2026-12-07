"""T17: dictionary-prior transfer to independently observed episode links."""
from collections import Counter, defaultdict
import random

# Hand-authored miniature lexicon, not extracted from OpenHowNet.
# Each entry: ambiguous word, two unique surface forms, two context cues.
PAIRS = [
    ("苹果", ("苹果水果","苹果果实","果园","果肉"), ("苹果公司","Apple公司","芯片","发布会")),
    ("小米", ("粟米","小米粮食","熬粥","谷物"), ("小米公司","小米品牌","手机","新品")),
    ("面", ("面条","面食","煮面","汤碗"), ("表面","物体表面","几何","涂层")),
    ("表", ("手表","腕表","表带","计时"), ("表格","数据表","列名","单元格")),
    ("花", ("花朵","鲜花","花瓣","花园"), ("花费","耗费","预算","支出")),
    ("包", ("背包","书包","肩带","拉链"), ("包裹动作","包扎","绷带","伤口")),
]
N=12

def lexicon(corrupt=False):
    alias=defaultdict(list)
    contexts={}
    for i,(word,a,b) in enumerate(PAIRS):
        for j,forms in enumerate((a,b)):
            s=2*i+j
            for w in (word,*forms[:2]):
                alias[w].append(s)
            contexts[s]=set(forms[2:])
        if corrupt:
            alias[a[1]]=[2*i+1]
    return alias,contexts

def retrieve(word,ctx,links,mode,prior):
    alias,contexts=prior
    literal={p[1][0]:2*i for i,p in enumerate(PAIRS)}
    literal.update({p[2][0]:2*i+1 for i,p in enumerate(PAIRS)})
    if mode=="literal":
        senses=[literal[word]] if word in literal else []
    else:
        senses=list(alias.get(word,()))
        if mode=="gated" and len(senses)>1:
            # Context may disambiguate; absent/conflicting context abstains.
            matched=[s for s in senses if contexts[s]&ctx]
            if len(matched)!=1:
                return None
            senses=matched
    counts=Counter()
    for s in senses:
        counts.update(links.get(s,{}))
    if not counts:
        return None
    ranked=counts.most_common()
    if len(ranked)>1 and ranked[0][1]<=ranked[1][1]:
        return None
    return ranked[0][0]

def trial(seed,n,noise,corrupt=False):
    rng=random.Random(seed)
    # Episode IDs assigned independently of lexical sense labels.
    ids=list(range(100,100+N)); rng.shuffle(ids)
    withheld=rng.randrange(N)
    links=defaultdict(Counter)
    for s in range(N):
        if s==withheld:
            continue
        for _ in range(n):
            y=ids[s] if rng.random()>=noise else rng.choice([v for v in ids if v!=ids[s] and v!=ids[withheld]])
            links[s][y]+=1
    queries=[]
    for i,(word,a,b) in enumerate(PAIRS):
        for j,f in enumerate((a,b)):
            s=2*i+j
            if s==withheld:
                queries.append(("unobserved",f[1],set(),None))
                continue
            queries.extend([
                ("seen",f[0],set(),ids[s]),
                ("alias",f[1],set(),ids[s]),
                ("context",word,{f[2]},ids[s]),
            ])
        queries.extend([
            ("ambiguous",word,set(),None),
            ("conflict",word,{a[2],b[2]},None),
            ("related",a[3],set(),None),
        ])
    queries.append(("unknown","青瓷星轨",set(),None))
    out={}
    prior=lexicon(corrupt)
    before={s:dict(c) for s,c in links.items()}
    for mode in ("literal","flat","gated"):
        tally=defaultdict(Counter)
        for kind,w,c,y in queries:
            r=retrieve(w,c,links,mode,prior)
            status=("abstain" if r is None else "hit" if r==y else "wrong")
            tally[kind][status]+=1
        out[mode]=tally
    assert before=={s:dict(c) for s,c in links.items()}
    return out

def main():
    for n,noise,corrupt in [(1,0,False),(1,.2,False),(3,.2,False),(8,.2,False),(3,.2,True)]:
        agg={m:defaultdict(Counter) for m in ("literal","flat","gated")}
        for seed in range(200):
            for m,rows in trial(seed,n,noise,corrupt).items():
                for kind,counts in rows.items():
                    agg[m][kind].update(counts)
        print("condition",n,noise,corrupt)
        for m,rows in agg.items():
            print(m,{k:tuple(round(v[status]/sum(v.values()),4) for status in ("hit","wrong","abstain")) for k,v in rows.items()})
    # No history -> no episode, regardless of dictionary.
    for m in ("literal","flat","gated"):
        assert retrieve("苹果",{"果园"},{},m,lexicon()) is None
    print("read-only and empty-history checks passed")

if __name__=="__main__":
    main()

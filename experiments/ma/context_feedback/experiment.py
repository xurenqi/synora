"""Synthetic reranking experiment; no production data or model calls.
Run: python experiment.py > results.json
"""
import random, math, statistics, json
from collections import defaultdict
MODES=('base','frequency','global','contextual')
SEEDS=range(100)
NTRAIN=360
NTEST=180

def generate(seed,scenario,noise):
    r=random.Random(seed)
    records=[]
    for t in range(NTRAIN+NTEST):
        c=r.randrange(12)
        # Each two contexts share the same four candidates, but need different memories.
        g=c//2; ids=list(range(g*4,g*4+4)); truth=ids[c%2]
        if scenario=='changed' and t>=NTRAIN//2 and c%3==0: truth=ids[2]
        # Scores represent an upstream retrieval ranker, NOT production MA scores.
        scores={i:max(.05,min(.95,r.gauss(.60 if i==truth else (.55 if i==ids[0] else .44),.16))) for i in ids}
        if r.random()<.10: scores.pop(truth) # retrieval misses cannot be fixed by reranking
        feedback={}
        for i in ids:
            z=r.random(); positive=(i==truth)
            if z<.20: feedback[i]=(2 if positive else -2) # idealized explicit user evidence
            elif z<.70: feedback[i]=(1 if positive != (r.random()<noise) else -1)
            else: feedback[i]=0 # no signal
        records.append((c,truth,scores,feedback))
    return records

def run(records,mode):
    freq=defaultdict(int); state={}; count=0; hits=0; covered=0; wrong=0
    def rating(key,t):
        a,b,old=state.get(key,(0.,0.,t)); decay=2**(-(t-old)/100)
        return a*decay,b*decay
    for t,(c,truth,base,feedback) in enumerate(records):
        def score(i):
            if mode=='base': return base[i]
            if mode=='frequency': return base[i]*(1+.5*min(1,freq[i]/8))
            key=i if mode=='global' else (c,i)
            a,b=rating(key,t)
            # zero-centered Beta(2,2) posterior adjustment, capped to [0.5,1.5].
            return base[i]*(1+.5*(a-b)/(4+a+b))
        chosen=max(base,key=lambda i:(score(i),-i))
        if t<NTRAIN:
            freq[chosen]+=1
            key=chosen if mode=='global' else (c,chosen)
            a,b=rating(key,t); f=feedback[chosen]
            if f: state[key]=(a+max(0,f),b+max(0,-f),t)
        else:
            count+=1;hits+=chosen==truth;covered+=truth in base;wrong+=chosen!=truth and truth in base
    return hits/count,covered/count,wrong/count

def main():
    out={}
    for scenario in ('stable','changed'):
        for noise in (.15,.35):
            samples={m:[] for m in MODES}
            for seed in SEEDS:
                records=generate(seed,scenario,noise)
                for m in MODES:samples[m].append(run(records,m))
            out[f'{scenario}_noise_{noise}']={m:{'top1':round(statistics.mean(x[0] for x in vals),5),'coverage':round(statistics.mean(x[1] for x in vals),5),'wrong_despite_candidate':round(statistics.mean(x[2] for x in vals),5),'delta_vs_base':round(statistics.mean(x[0]-y[0] for x,y in zip(vals,samples['base'])),5)} for m,vals in samples.items()}
    print(json.dumps({'seeds':100,'train_per_seed':NTRAIN,'test_per_seed':NTEST,'results':out},indent=2))
if __name__=='__main__':main()

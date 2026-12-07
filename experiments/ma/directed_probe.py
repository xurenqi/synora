"""T13: budget-matched, directed evidence probes in a synthetic sandbox."""
import numpy as np
from collections import deque

COST = .12
PERIOD = 20
N = 1200
SEEDS = 20
PHASES = np.array([[.90,.90,.50,.90],[.50,.90,.50,.10],
                   [.10,.90,.50,.50],[.90,.90,.50,.90]])

def run(seed, feedback=.25, stable=False, selective=False):
    rng = np.random.default_rng(seed)
    phases = np.repeat(PHASES[:1],4,axis=0) if stable else PHASES
    n = N*4
    cue = rng.integers(0,4,n)
    target = rng.integers(0,2,n)
    p = phases[np.arange(n)//N]
    evidence = np.where(rng.random(n)<p[np.arange(n),cue],target,1-target)
    verify_prob = np.array([.2,1.,1.,.2])*feedback if selective else np.full(4,feedback)
    verified = rng.random(n)<verify_prob[cue]
    # Separate sandbox probe: can choose any cue, independent observations.
    probe_hit = rng.random((n,4))<p
    probe_verified = rng.random((n,4))<verify_prob
    random_cue = rng.integers(0,4,n)
    initial = rng.random((4,32))<phases[0,:,None]
    out = {}
    for policy in ("none","random","stale","directed","oracle"):
        hist = [deque(map(int,r),maxlen=32) for r in initial]
        count = np.array([sum(r) for r in hist],float)
        last = np.zeros(4,int)
        recent = np.zeros(4)
        totals = np.zeros((4,4))
        chosen = np.zeros(4,int)
        for t in range(n):
            c = cue[t]
            m = (count[c]+1)/34
            sd = (m*(1-m)/35)**.5
            if policy=="oracle":
                m=p[t,c]; sd=0
            use=abs(m-.5)-sd>COST
            # Only the evaluator sees unrequested evidence/outcomes.
            pred=(evidence[t] if m>=.5 else 1-evidence[t]) if use else 0
            hit=pred==target[t]
            ph=t//N
            totals[ph] += (hit,int(use),0,hit-COST*int(use))
            def learn(k,b):
                count[k]+=int(b)-hist[k][0]
                hist[k].append(int(b))
                last[k]=t+1
            if use and verified[t] and policy!="oracle":
                learn(c,evidence[t]==target[t])
            if (t+1)%PERIOD==0 and policy not in ("none","oracle"):
                age=t+1-last
                if policy=="random":
                    k=random_cue[t]
                elif policy=="stale":
                    k=int(np.argmax(age))
                else:
                    # Discount confidence with time since independent verification.
                    # High uncertainty about evidence utility near the action boundary
                    # increases priority. No access to hidden reliability or future data.
                    m=(count+1)/34
                    sd=np.sqrt(m*(1-m)/35)
                    uncertainty=np.sqrt(sd**2+.25*(1-np.exp(-age/250)))
                    distance=np.abs(np.abs(m-.5)-COST)
                    priority=uncertainty*np.exp(-.5*(distance/uncertainty)**2)
                    # Small age bonus avoids permanent neglect.
                    priority += .10*(1-np.exp(-age/250))
                    k=int(np.argmax(priority))
                chosen[k]+=1
                totals[ph,2]+=1
                totals[ph,3]-=COST
                if probe_verified[t,k]:
                    learn(k,probe_hit[t,k])
        out[policy]=(totals/N,chosen)
    return out

def main():
    for feedback,stable,selective in ((.25,False,False),(.05,False,False),
                                      (0.,False,False),(.25,True,False),
                                      (.25,False,True)):
        runs=[run(20261208+i,feedback,stable,selective) for i in range(SEEDS)]
        print("condition",feedback,stable,selective)
        for k in runs[0]:
            x=np.stack([r[k][0] for r in runs])
            counts=np.stack([r[k][1] for r in runs])
            print(k, "mean",np.round(x.mean(axis=(0,1)),4),
                  "phase utility",np.round(x[:,:,3].mean(axis=0),4),
                  "probes",counts.sum(axis=0).tolist())
        for k in ("stale","directed"):
            diff=np.array([(r[k][0][:,3]-r["random"][0][:,3]).mean() for r in runs])
            print(k,"minus random",round(diff.mean(),5),"seed SD",round(diff.std(ddof=1),5))
        assert all(r[k][1].sum()==N*4//PERIOD for r in runs for k in ("random","stale","directed"))
        if feedback==0:
            for r in runs:
                for k in ("random","stale","directed"):
                    assert np.allclose(r[k][0][:,3],r["none"][0][:,3]-COST/PERIOD)
    print("equal probe budget and zero-feedback invariance checks passed")

if __name__=="__main__":
    main()

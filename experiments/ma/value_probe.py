"""T14: optional value-of-information probes, synthetic sandbox only."""
import numpy as np

COST = .12
GRID = np.array([.1,.5,.9])
HAZARD = .002
HORIZON = 80
PERIOD = 20
PHASE = 1200

def probe_value(b, feedback, rate):
    """One-step EVSI, multiplied by an approximate future-use horizon."""
    m = b @ GRID
    base = np.maximum(0, np.abs(m-.5)-COST)
    # For each possible verified result, compute probability-weighted posterior utility.
    hit = b * GRID
    miss = b * (1-GRID)
    def weighted_value(x):
        return np.maximum(0, np.abs(x @ (GRID-.5))-COST*x.sum(axis=-1))
    evsi = np.maximum(0, weighted_value(hit)+weighted_value(miss)-base)
    effective_horizon = sum((1-HAZARD)**k for k in range(1,HORIZON+1))
    return feedback * rate * effective_horizon * evsi - COST

def run(condition, seeds=20):
    rng = np.random.default_rng(20261208)
    n=4*PHASE
    phase=np.array([[.9,.9,.5,.9],[.5,.9,.5,.1],
                    [.1,.9,.5,.5],[.9,.9,.5,.9]])
    fb=np.full(4,.25)
    if condition=="sparse": fb[:]=.05
    elif condition=="none": fb[:]=0.
    elif condition=="stable": phase[:]=phase[0]
    elif condition=="selective": fb[[0,3]]=.05
    elif condition=="offgrid": phase=np.array([[.78,.82,.55,.75],[.6,.82,.55,.3],[.25,.82,.55,.6],[.78,.82,.55,.75]])
    # Independent generator draws per seed; matched across policies.
    idx=np.arange(seeds)
    initial=rng.random((seeds,4,32))<phase[0][None,:,None]
    cue=rng.integers(0,4,(n,seeds))
    y=rng.integers(0,2,(n,seeds))
    p=phase[np.arange(n)//PHASE]
    hit=rng.random((n,seeds))<p[np.arange(n)[:,None],cue]
    e=np.where(hit,y,1-y)
    verified=rng.random((n,seeds))<fb[cue]
    probe_hit=rng.random((n,seeds,4))<p[:,None,:]
    probe_verified=rng.random((n,seeds,4))<fb
    random_cue=rng.integers(0,4,(n,seeds))
    out={}
    for policy in ("recent","none","random","value"):
        ll=initial.sum(axis=-1)[...,None]*np.log(GRID)+(32-initial.sum(axis=-1)[...,None])*np.log(1-GRID)
        b=np.exp(ll-ll.max(axis=-1,keepdims=True))
        b/=b.sum(axis=-1,keepdims=True)
        recent=initial.copy()
        pos=np.zeros((seeds,4),int)
        f_yes=np.ones((seeds,4)); f_total=np.full((seeds,4),2.)
        frequency=np.ones((seeds,4))
        score=np.zeros((seeds,4))
        phase_net=np.zeros((seeds,4))
        probes=np.zeros((seeds,4),int)
        def learn(k, acquired, valid, success):
            ix=idx[acquired]; kk=k[acquired]
            f_total[ix,kk]+=1
            f_yes[ix,kk]+=valid[acquired]
            mask=acquired & valid
            ix=idx[mask]; kk=k[mask]
            post=b[ix,kk]*np.where(success[mask,None],GRID,1-GRID)
            b[ix,kk]=post/post.sum(axis=-1,keepdims=True)
            recent[ix,kk,pos[ix,kk]]=success[mask]
            pos[ix,kk]=(pos[ix,kk]+1)%32
        for t in range(n):
            b=(1-HAZARD)*b+HAZARD/len(GRID)
            c=cue[t]
            frequency[idx,c]+=1
            m=b[idx,c]@GRID
            if policy=="recent":
                m=(recent[idx,c].sum(axis=-1)+1)/34
                sd=np.sqrt(m*(1-m)/35)
                use=np.abs(m-.5)-sd>COST
            else:
                use=np.abs(m-.5)>COST
            pred=np.where(use,np.where(m>=.5,e[t],1-e[t]),0)
            correct=pred==y[t]
            utility=correct-COST*use
            learn(c,use,verified[t],hit[t])
            extra=np.zeros(seeds,bool)
            if (t+1)%PERIOD==0 and policy not in ("recent","none"):
                if policy=="random":
                    k=random_cue[t]; extra[:]=True
                else:
                    priority=probe_value(b,f_yes/f_total,frequency/frequency.sum(axis=1,keepdims=True))
                    k=priority.argmax(axis=1)
                    extra=priority[idx,k]>0
                probes[idx[extra],k[extra]]+=1
                learn(k,extra,probe_verified[t,idx,k],probe_hit[t,idx,k])
                utility=utility-COST*extra
            score+=np.column_stack((correct,use,extra,utility))
            phase_net[:,t//PHASE]+=utility
        out[policy]=(score/n,phase_net/PHASE,probes)
    assert np.all(out["random"][2].sum(axis=1)==n//PERIOD)
    assert np.all(out["value"][2].sum(axis=1)<=n//PERIOD)
    if condition=="none":
        # No verified data: actions and accuracy are identical; probes only incur synthetic cost.
        for policy in ("random","value"):
            assert np.allclose(out[policy][0][:,:2],out["none"][0][:,:2])
            assert np.allclose(out[policy][0][:,3],out["none"][0][:,3]-COST*out[policy][0][:,2])
    return out

def main():
    assert np.allclose(probe_value(np.array([[0,1,0.]]),1.,1.),-COST)
    assert np.allclose(probe_value(np.array([[.5,0,.5]]),0.,1.),-COST)
    assert probe_value(np.array([[.5,0,.5]]),1.,1.)[0]>0
    for condition in ("changing","sparse","none","stable","selective","offgrid"):
        out=run(condition)
        print(condition)
        for k,(s,phase,probes) in out.items():
            print(k, np.round(s.mean(axis=0),5), "phase",np.round(phase.mean(axis=0),5),
                  "probes",probes.sum(axis=0).tolist())
        diff=out["value"][0][:,3]-out["none"][0][:,3]
        print("value-none",round(diff.mean(),5),"paired SD",round(diff.std(ddof=1),5))
    global HAZARD
    original=HAZARD
    try:
        for h in (0.,.0002):
            HAZARD=h
            print("sensitivity hazard",h)
            for condition in ("changing","stable","sparse"):
                out=run(condition)
                print(condition,{k:np.round(s.mean(axis=0)[[2,3]],5).tolist()
                                 for k,(s,_,__) in out.items()})
    finally:
        HAZARD=original
    print("checks passed")

if __name__=="__main__":
    main()

"""T15: observation-clock reliability learning, synthetic independent experiment."""
import numpy as np

GRID=np.linspace(.05,.95,19)
HAZARDS=np.array([0.,.005,.08,.25])
COST=.12
PHASE=800
SEEDS=24

def initial_model(initial):
    k=initial.sum(axis=-1)[...,None]
    log=k*np.log(GRID)+(initial.shape[-1]-k)*np.log(1-GRID)
    b=np.exp(log-log.max(axis=-1,keepdims=True))
    return b/b.sum(axis=-1,keepdims=True)

def predict_step(b,h):
    return (1-h)*b+h/len(GRID)

def run(condition,seed=20261210,seeds=SEEDS):
    rng=np.random.default_rng(seed)
    phase=np.array([[.9,.9,.5,.9],[.5,.9,.5,.1],
                    [.1,.9,.5,.5],[.9,.9,.5,.9]])
    feedback=np.full(4,.25)
    if condition=="sparse": feedback[:]=.05
    if condition=="zero": feedback[:]=0
    if condition=="stable": phase[:]=phase[0]
    if condition=="selective": feedback[[0,3]]=.05
    if condition=="offgrid":
        phase=np.array([[.78,.83,.54,.75],[.59,.83,.54,.29],
                        [.23,.83,.54,.59],[.78,.83,.54,.75]])
    n=4*PHASE
    truth=phase[np.arange(n)//PHASE]
    initial=rng.random((seeds,4,32))<phase[0][None,:,None]
    cue=rng.integers(0,4,(n,seeds))
    target=rng.integers(0,2,(n,seeds))
    hit=rng.random((n,seeds))<truth[np.arange(n)[:,None],cue]
    evidence=np.where(hit,target,1-target)
    verified=rng.random((n,seeds))<feedback[cue]
    idx=np.arange(seeds)
    base=initial_model(initial)
    out={}
    for name in ("recent","frozen","time","slow","fast","ensemble","oracle"):
        b=base.copy()
        models=np.repeat(base[:,:,None,:],len(HAZARDS),axis=2)
        weights=np.full((seeds,4,len(HAZARDS)),1/len(HAZARDS))
        recent=initial.copy()
        pos=np.zeros((seeds,4),int)
        score=np.zeros((seeds,4,3))
        for t in range(n):
            c=cue[t]
            if name=="time":
                b=predict_step(b,.002)
            if name=="ensemble":
                m=np.sum(weights[idx,c]*(models[idx,c]@GRID),axis=-1)
            elif name=="recent":
                m=(recent[idx,c].sum(axis=-1)+1)/34
            elif name=="oracle":
                m=truth[t,c]
            else:
                m=b[idx,c]@GRID
            # Same point-estimate decision gate for all learners.
            use=np.abs(m-.5)>COST
            prediction=np.where(use,np.where(m>=.5,evidence[t],1-evidence[t]),0)
            correct=prediction==target[t]
            score[:,t//PHASE]+=np.column_stack((correct,use,correct-COST*use))
            mask=use&verified[t]
            ii=idx[mask]; cc=c[mask]; yes=hit[t,mask]
            if name=="recent":
                recent[ii,cc,pos[ii,cc]]=yes
                pos[ii,cc]=(pos[ii,cc]+1)%32
            elif name in ("time","slow","fast"):
                h={"time":0.,"slow":.005,"fast":.08}[name]
                prior=predict_step(b[ii,cc],h)
                post=prior*np.where(yes[:,None],GRID,1-GRID)
                b[ii,cc]=post/post.sum(axis=-1,keepdims=True)
            elif name=="ensemble":
                prior=predict_step(models[ii,cc],HAZARDS[None,:,None])
                post=prior*np.where(yes[:,None,None],GRID,1-GRID)
                likelihood=post.sum(axis=-1)
                models[ii,cc]=post/likelihood[...,None]
                w=(.98*weights[ii,cc]+.02/len(HAZARDS))*likelihood
                weights[ii,cc]=w/w.sum(axis=-1,keepdims=True)
        out[name]=score/PHASE
        if name=="ensemble":
            assert np.allclose(weights.sum(axis=-1),1)
            assert np.allclose(models.sum(axis=-1),1)
            if condition=="zero":
                assert np.array_equal(models,np.repeat(base[:,:,None,:],len(HAZARDS),axis=2))
                assert np.all(weights==1/len(HAZARDS))
    if condition=="zero":
        for name in ("slow","fast","ensemble"):
            assert np.array_equal(out[name],out["frozen"])
    return out

def main():
    for condition in ("changing","sparse","zero","stable","selective","offgrid"):
        out=run(condition)
        print(condition)
        for name,a in out.items():
            print(name,"accuracy/request/net",np.round(a.mean(axis=(0,1)),5),
                  "phase net",np.round(a[:,:,2].mean(axis=0),5))
        diff=(out["ensemble"][:,:,2]-out["recent"][:,:,2]).mean(axis=1)
        print("ensemble-recent paired mean/SD",round(diff.mean(),5),round(diff.std(ddof=1),5))
    print("normalization and no-feedback invariance assertions passed")

if __name__=="__main__":
    main()

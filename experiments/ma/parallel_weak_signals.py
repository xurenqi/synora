"""T18: parallel weak evidence and duplicate-source control (synthetic)."""
import numpy as np

def experiment(seed=20261208, n=10000):
    rng = np.random.default_rng(seed)
    def world(groups=16, duplicates=0, signal=.5, common=0.):
        y = rng.integers(0, 4, n)
        x = np.sqrt(1-common)*rng.normal(size=(n,groups,4))
        x += np.sqrt(common)*rng.normal(size=(n,1,4))
        x[np.arange(n)[:,None],np.arange(groups//2)[None,:],y[:,None]] += signal
        expanded = np.concatenate([x,np.repeat(x[:,-1:,:],duplicates,axis=1)],axis=1)
        return {"max":expanded.max(axis=1),"sum":expanded.sum(axis=1),
                "unique":x.sum(axis=1)}, y

    def margin(s):
        z = np.sort(s,axis=1)
        return z[:,-1]-z[:,-2]

    for groups in (16,64):
        cal,_ = world(groups=groups,signal=0.)
        thresholds = {k:np.quantile(margin(s),.95) for k,s in cal.items()}
        for dup,common in ((0,0.),(32,0.),(128,0.),(0,.25),(32,.25)):
            scores,y = world(groups,dup,common=common)
            null,_ = world(groups,dup,signal=0.,common=common)
            print("groups/duplicates/common",groups,dup,common)
            for k,s in scores.items():
                correct = s.argmax(axis=1)==y
                accepted = margin(s)>thresholds[k]
                vals = [correct.mean(),(accepted&correct).mean(),
                        (accepted&~correct).mean(),(~accepted).mean(),
                        (margin(null[k])>thresholds[k]).mean()]
                print(k,*np.round(vals,4))
            if dup==0:
                assert np.array_equal(scores["sum"],scores["unique"])

    # Exact replication of one known source cannot change the unique-source score.
    x = rng.normal(size=(16,4))
    ids = list(range(16))+[15]*128
    rows = np.concatenate([x,np.repeat(x[-1:],128,axis=0)])
    unique = {i:r for i,r in zip(ids,rows)}
    assert np.array_equal(np.stack(list(unique.values())).sum(axis=0),x.sum(axis=0))
    print("exact duplicate-source invariance: PASS")

if __name__=="__main__":
    experiment()

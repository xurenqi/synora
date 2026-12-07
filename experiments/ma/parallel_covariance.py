"""T19: covariance-aware weak-evidence aggregation, synthetic sandbox."""
import numpy as np

N = 64
FIT = 2000
CAL = 4000
TEST = 10000
SHRINK = .05
REGIMES = {
    "independent": (0.,)*4,
    "shared": (.25,)*4,
    "blocks": (0., .1, .6, .9),
    "reversed_blocks": (.9, .6, .1, 0.),
}
def world(rng, n, regime, signal=False, informative="first"):
    rho = np.array(REGIMES[regime])
    x = rng.normal(size=(n,4,16,4))
    if regime == "shared":
        common = rng.normal(size=(n,1,1,4))
    else:
        common = rng.normal(size=(n,4,1,4))
    x = (x*np.sqrt(1-rho)[None,:,None,None]
         + common*np.sqrt(rho)[None,:,None,None]).reshape(n,N,4)
    y = rng.integers(0,4,n)
    if signal:
        ids = np.arange(N//2) if informative=="first" else np.arange(N//2,N)
        x[np.arange(n)[:,None],ids[None,:],y[:,None]] += .5
    return x,y

def fit(x):
    z = x.transpose(0,2,1).reshape(-1,N)
    cov = np.cov(z,rowvar=False)
    cov = (1-SHRINK)*cov+SHRINK*np.eye(N)*np.trace(cov)/N
    w = np.linalg.solve(cov,np.ones(N))
    # Nonnegative clipped GLS heuristic, not the constrained optimum.
    w = np.maximum(w,0)
    return w/w.sum()

def score(x,w):
    return np.einsum("nsc,s->nc",x,w,optimize=False)

def margin(s):
    z = np.sort(s,axis=1)
    return z[:,-1]-z[:,-2]

def evaluate(x,y,null,w,threshold):
    s = score(x,w)
    correct = s.argmax(axis=1)==y
    accept = margin(s)>threshold
    return np.array([correct.mean(),(correct&accept).mean(),
                     (~correct&accept).mean(),(~accept).mean(),
                     (margin(score(null,w))>threshold).mean()])

def main():
    rng = np.random.default_rng(20261208)
    equal = np.full(N,1/N)
    weights,calibration,thresholds = {},{},{}
    # Fit and threshold calibration are separate independent samples.
    for regime in REGIMES:
        x,_ = world(rng,FIT,regime)
        weights[regime]=fit(x)
        x,_ = world(rng,CAL,regime)
        calibration[regime]=x
        thresholds[regime] = (np.quantile(margin(score(x,equal)),.95),
                              np.quantile(margin(score(x,weights[regime])),.95))
    assert all(np.all(w>=0) and np.isclose(w.sum(),1) for w in weights.values())
    robust=max(v[0] for v in thresholds.values())
    print("weights by source group",
          {k:np.round(w.reshape(4,16).sum(axis=1),4).tolist() for k,w in weights.items()})
    for train,test,informative in [
        ("independent","independent","first"),
        ("independent","shared","first"),
        ("shared","shared","first"),
        ("blocks","blocks","first"),
        ("blocks","blocks","last"),
        ("blocks","reversed_blocks","first"),
    ]:
        x,y=world(rng,TEST,test,True,informative)
        null,_=world(rng,TEST,test)
        a,b=thresholds[train]
        print(train,test,informative)
        for name,w,t in [("equal",equal,a),("gls",weights[train],b),
                         ("robust_equal",equal,robust)]:
            v=evaluate(x,y,null,w,t)
            assert np.isclose(v[1:4].sum(),1)
            print(name, *np.round(v,4))
    print("normalized weights and metric accounting: PASS")

if __name__=="__main__":
    main()

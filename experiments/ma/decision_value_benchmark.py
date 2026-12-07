import numpy as np
def world(seed,n,shift=False):
    r=np.random.default_rng(seed)
    s,d,v,h=r.uniform(0,1,(4,n)) # activation, mismatch, evidence availability, conflict
    p0=.92-.70*d
    p1=np.clip(p0+(1-p0)*v*(.15+.75*s)-p0*h*(.10+.25*s),0,1)
    if shift:
        p1=np.clip(p0+(1-p0)*(1-v)*(.15+.75*s)-p0*h*(.10+.25*s),0,1)
    # same latent random draw, compare two counterfactuals, only logged action available to fit
    u=r.random(n)
    outcomes=np.column_stack([u<p0,u<p1]).astype(float)
    logged=r.integers(0,2,n)
    return np.column_stack([s,d,v,h]), np.column_stack([p0,p1]), outcomes,logged

def features(x,full):
    s,d,v,h=x.T
    if not full:return np.column_stack([np.ones(len(s)),s])
    return np.column_stack([np.ones(len(s)),s,d,v,h,d*v,s*v,s*d*v,s*h,d*h,s*d*h])

def fit(x,y,a,full):
    z=features(x,full)
    return np.column_stack([np.linalg.lstsq(z[a==j],y[a==j,j],rcond=None)[0] for j in range(2)])

def eval_policy(x,p,y,weights,full,cost=.12):
    q=features(x,full)@weights
    a=(q[:,1]-q[:,0]>cost).astype(int)
    return metrics(a,p,y,cost)
def metrics(a,p,y,cost):
    j=np.arange(len(a)); u=p[j,a]-cost*a
    return tuple(np.round([y[j,a].mean(),a.mean(),u.mean(),(np.max(p-np.array([0,cost]),axis=1)-u).mean()],4))

x,p,y,a=world(20261208,30000)
w1=fit(x,y,a,False);w2=fit(x,y,a,True)
for shift in (False,True):
    x,p,y,a=world(20261209,20000,shift)
    print("shift",shift)
    for label,act in [("direct",np.zeros(len(x),int)),("always",np.ones(len(x),int)),("strength heuristic",(x[:,0]>.5).astype(int)),("strength learned",(features(x,False)@w1@np.array([-1,1])>.12).astype(int)),("full learned",(features(x,True)@w2@np.array([-1,1])>.12).astype(int)),("oracle",(p[:,1]-p[:,0]>.12).astype(int))]:
        print(label,metrics(act,p,y,.12))
    if not shift:
        high=(x[:,0]>.8)
        low=(x[:,0]<.3)
        print("high activation unnecessary",np.mean(p[high,1]-p[high,0]<=.12),"low activation useful",np.mean(p[low,1]-p[low,0]>.12))

def reduced(x):
    s,d,v,h=x.T
    return np.column_stack([np.ones(len(s)),d,v,h,d*v,d*h])
def fit_reduced(x,y,a):
    z=reduced(x)
    return np.column_stack([np.linalg.lstsq(z[a==j],y[a==j,j],rcond=None)[0] for j in range(2)])
x,p,y,a=world(20261208,30000)
wr=fit_reduced(x,y,a)
x,p,y,a=world(20261209,20000)
print("no activation",metrics((reduced(x)@wr@np.array([-1,1])>.12).astype(int),p,y,.12))
for n in (200,1000,3000,30000):
    vals=[]
    for seed in range(20):
        xt,pt,yt,at=world(seed,n)
        weights=fit(xt,yt,at,True)
        vals.append(eval_policy(x,p,y,weights,True))
    print(n,np.round(np.mean(vals,axis=0),4),np.round(np.std(vals,axis=0),4))

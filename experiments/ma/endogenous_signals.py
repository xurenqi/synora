"""T11: endogenous predictive signals and value of evidence, synthetic only."""
import numpy as np

class Field:
    def __init__(self):
        self.count = np.ones((2, 4, 2), dtype=float)
        self.reliable = np.ones((2, 4, 2, 2), dtype=float)

    def observe(self, context, cue, target, evidence):
        self.count[context, cue, target] += 1
        self.reliable[context, cue, target, evidence] += 1

    def signals(self, context, cue):
        counts = self.count[context, cue]
        p = counts / counts.sum()
        pooled = self.count[:, cue].sum(axis=0)
        pooled = pooled / pooled.sum()
        reliability = self.reliable[context, cue]
        channel = reliability / reliability.sum(axis=1, keepdims=True)
        joint = p[:, None] * channel
        # Bayes-optimal expected accuracy with one additional observation.
        gain = joint.max(axis=0).sum() - p.max()
        entropy = -np.sum(p * np.log2(p))
        disagreement = abs(p[1] - pooled[1])
        return p, channel, float(entropy), float(disagreement), float(gain)

def world(seed, n, shift=False):
    rng = np.random.default_rng(seed)
    context = rng.integers(0, 2, n)
    cue = rng.integers(0, 4, n)
    # Same cue has different outcomes in different observed contexts.
    p = np.array([[.95,.55,.85,.50],[.05,.45,.15,.50]])[context,cue]
    reliability = np.array([[.90,.90,.55,.50],[.90,.90,.55,.50]])[context,cue]
    if shift:
        reliability = 1-reliability
    target = (rng.random(n)<p).astype(int)
    evidence = np.where(rng.random(n)<reliability,target,1-target)
    return np.column_stack([context,cue,target,evidence])

def evaluate(field, rows, cost=.12):
    stats = {k:[0,0] for k in ("direct","always","entropy","value")}
    signals = {(c,q):field.signals(c,q) for c in range(2) for q in range(4)}
    for c,q,y,e in rows:
        p, channel, entropy, disagreement, gain = signals[c,q]
        direct = int(np.argmax(p))
        informed = int(np.argmax(p * channel[:,e]))
        for k, use in (("direct",False),("always",True),
                       ("entropy",entropy>.8),("value",gain>cost)):
            stats[k][0] += int((informed if use else direct)==y)
            stats[k][1] += int(use)
    return {k:tuple(round(v,4) for v in (a/len(rows),b/len(rows),(a-cost*b)/len(rows))) for k,(a,b) in stats.items()}

def main():
    f=Field()
    for row in world(20261208,12000):
        f.observe(*row)
    for q in range(4):
        p,ch,h,d,g=f.signals(0,q)
        print(q, "p",np.round(p,3), "entropy",round(h,3),"context_delta",round(d,3),"gain",round(g,3))
    before=(f.count.tobytes(),f.reliable.tobytes())
    for shift in (False,True):
        print("shift",shift,evaluate(f,world(20261209,16000,shift)))
    assert (f.count.tobytes(),f.reliable.tobytes())==before
    # Identical cues and evidence marginals, reversed target mapping.
    g=Field()
    for c,q,y,e in world(20261208,12000):
        g.observe(c,q,1-y,1-e)
    assert np.allclose(f.signals(0,0)[0],g.signals(0,0)[0][::-1])
    print("paired reversal and read-only checks passed")

if __name__=="__main__":
    main()

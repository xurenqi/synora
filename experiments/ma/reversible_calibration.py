"""T12: selective evidence feedback and reversible reliability, synthetic only."""
from collections import deque
import math
import numpy as np

COST = .12
PHASES = ((.90,.90,.50,.90), (.50,.90,.50,.10),
          (.10,.90,.50,.50), (.90,.90,.50,.90))

class Calibration:
    def __init__(self, initial, window=None):
        self.window = window
        self.rows = [deque(map(int, x), maxlen=window) for x in initial]
        self.count = [sum(x) for x in self.rows]

    def estimate(self, cue):
        n = len(self.rows[cue])
        p = (self.count[cue]+1)/(n+2)
        uncertainty = math.sqrt(p*(1-p)/(n+3))
        return p, uncertainty

    def observe(self, cue, evidence, target, *, verified):
        # No learning from an unverified outcome or unobserved evidence.
        if not verified or evidence is None or target is None:
            return False
        b = int(evidence == target)
        q = self.rows[cue]
        if self.window is not None and len(q) == self.window:
            self.count[cue] -= q[0]
        q.append(b)
        self.count[cue] += b
        return True

def trial(seed, n=2000, feedback=.25, probe=.10):
    rng = np.random.default_rng(seed)
    initial = rng.random((4,100)) < np.asarray(PHASES[0])[:,None]
    cue = rng.integers(0,4,(4,n))
    target = rng.integers(0,2,(4,n))
    correct = rng.random((4,n)) < np.asarray(PHASES)[np.arange(4)[:,None],cue]
    evidence = np.where(correct,target,1-target)
    verified = rng.random((4,n)) < feedback
    explore = rng.random((4,n)) < probe
    outputs = {}
    for policy,window,adaptive,probes in (
        ("frozen",None,False,False), ("cumulative",None,True,False),
        ("recent",32,True,False), ("recent_probe",32,True,True),
        ("direct",None,False,False), ("oracle",None,False,False)):
        model = Calibration(initial,window)
        totals = np.zeros((4,3))
        for phase in range(4):
            for i in range(n):
                c,y,e = int(cue[phase,i]),int(target[phase,i]),int(evidence[phase,i])
                p,sd = model.estimate(c)
                use = abs(p-.5)-1.0*sd > COST
                if policy=="direct":
                    use=False
                elif policy=="oracle":
                    p=PHASES[phase][c]
                    use=abs(p-.5)>COST
                elif probes and explore[phase,i]:
                    use=True
                # Selection and sign are decided before the evidence or target is read.
                guess=(e if p>=.5 else 1-e) if use else 0
                hit=int(guess==y)
                totals[phase] += (hit,int(use),hit-COST*int(use))
                if adaptive:
                    model.observe(c,e if use else None,y if verified[phase,i] else None,
                                  verified=bool(verified[phase,i]))
        outputs[policy]=totals/n
    return outputs

def checks():
    m=Calibration([[1]*32]*4,32)
    before=(tuple(map(tuple,m.rows)),tuple(m.count))
    for _ in range(100):
        m.observe(0,1,0,verified=False)
        m.observe(0,None,0,verified=True)
        m.estimate(0)
    assert before==(tuple(map(tuple,m.rows)),tuple(m.count))
    for _ in range(32):
        m.observe(0,0,1,verified=True)
    assert m.count[0]==0 and len(m.rows[0])==32
    assert m.estimate(0)[0]<.05
    assert m.count[1]==32
    for _ in range(32):
        m.observe(0,1,1,verified=True)
    assert m.estimate(0)[0]>.95
    print("read-only, feedback gating, reversal, bounded window, cue isolation passed")

def main():
    checks()
    for feedback in (.25,.05,0.):
        result=[trial(20261208+i,feedback=feedback) for i in range(20)]
        print("feedback",feedback)
        for k in result[0]:
            x=np.stack([r[k] for r in result])
            print(k,"phase utility",np.round(x[:,:,2].mean(axis=0),4),
                  "overall",np.round(x.mean(axis=(0,1)),4),
                  "utility SD",round(x[:,:,2].mean(axis=1).std(),4))

if __name__=="__main__":
    main()

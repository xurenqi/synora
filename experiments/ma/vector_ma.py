"""T9 vector-driven temporal association, isolated research prototype.
No model download, production access, or inferred event labels.
"""
import numpy as np


class VectorMA:
    def __init__(self, dimension, *, half_life=30., similarity=.55):
        if dimension < 1 or not np.isfinite(half_life) or half_life <= 0 or not 0 < similarity < 1:
            raise ValueError('parameters')
        self.dimension = dimension
        self.half_life = half_life
        self.similarity = similarity
        self.rows = {}

    def unit(self, vector):
        v = np.asarray(vector, dtype=np.float64)
        if v.shape != (self.dimension,) or not np.all(np.isfinite(v)):
            raise ValueError('invalid vector')
        norm = np.linalg.norm(v)
        if not np.isfinite(norm) or norm <= 0:
            raise ValueError('zero or invalid norm')
        return tuple(v / norm)

    def observe(self, ref, vector, now, previous=None):
        """Call only for an independently observed record and actual prior turn."""
        if not isinstance(ref, str) or not ref or not np.isfinite(now):
            raise ValueError('invalid observation')
        v = self.unit(vector)
        if previous is not None and (previous not in self.rows or self.rows[previous][1] > now or previous == ref):
            raise ValueError('invalid previous')
        row = (v, float(now), previous)
        if ref in self.rows:
            if self.rows[ref] != row:
                raise ValueError('conflicting replay')
            return False
        self.rows[ref] = row
        return True

    def kernel(self, a, b):
        return np.maximum(0., (a @ b.T - self.similarity)/(1-self.similarity))**2

    def activate(self, vector, now, *, exclude=(), hops=2, limit=3, margin=.02):
        """Read-only positive excess over background. Single-owner prototype.
        Score is not a probability. All eligible rows compete; no ID tie breaker.
        """
        if not np.isfinite(now) or not 1 <= hops <= 4 or not 1 <= limit <= 20 or not 0 <= margin <= 1:
            raise ValueError('options')
        q = np.asarray(self.unit(vector))
        live = {r: row for r, row in self.rows.items() if row[1] <= now}
        refs = list(live)
        edges = [(row[2], r) for r, row in live.items() if row[2] in live]
        if len(edges)<2:
            return []
        src = np.asarray([live[a][0] for a,b in edges]); dst = np.asarray([live[b][0] for a,b in edges])
        weights = np.asarray([2**(-(now-live[b][1])/self.half_life) for a,b in edges])
        if weights.sum() <= 0:
            return []
        prior = weights/weights.sum()
        def step(affinity):
            w = affinity * weights
            mass = w.sum()
            if mass <= 0:
                return np.zeros(len(edges))
            return np.maximum(0.,w/mass-prior)*mass/(mass+2.)
        signal = step(self.kernel(q, src))
        accumulated = signal.copy()
        # Bounded spreading through semantically similar observed sources.
        # No graph edits; subtract background at every step.
        transition = self.kernel(dst, src)
        for _ in range(1,hops):
            signal = .6*sum((m*step(row) for m,row in zip(signal,transition) if m>0),
                             np.zeros(len(edges)))
            accumulated += signal
        excluded = set(exclude)
        cand = np.asarray([live[r][0] for r in refs])
        scores = accumulated @ self.kernel(dst,cand)
        ranked = sorted([(r,float(s)) for r,s in zip(refs,scores) if r not in excluded and s>=.05],key=lambda x:-x[1])
        if len(ranked)>limit and ranked[limit-1][1]-ranked[limit][1]<=margin:
            cutoff=ranked[limit-1][1]
            return [r for r in ranked[:limit] if r[1]-cutoff>margin]
        return ranked[:limit]

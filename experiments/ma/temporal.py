"""Isolated temporal predictive association experiment; no production access."""
from collections import Counter, defaultdict
from math import log


class TemporalMA:
    def __init__(self, horizon=3, gamma=.6, alpha=2.0):
        if horizon < 1 or not 0 < gamma <= 1 or alpha <= 0:
            raise ValueError('parameters')
        self.horizon, self.gamma, self.alpha = horizon, gamma, alpha
        self.segments = {}
        self.seen = set()
        self.count = defaultdict(Counter)
        self.total = Counter()
        self.prior = Counter()

    def observe(self, owner, segment, rows):
        """Learn from a complete bounded chronological segment, not recall output.
        Rows are (source_id, normalized features). No cross-segment transitions.
        Identical replay is a no-op; conflicting replay is rejected.
        """
        rows = tuple((ref, frozenset(features)) for ref, features in rows)
        key = (owner, segment)
        if key in self.segments:
            if self.segments[key] != rows:
                raise ValueError('conflicting replay')
            return False
        refs = {(owner, ref) for ref, _ in rows}
        if len(refs) != len(rows) or refs & self.seen:
            raise ValueError('overlapping source')
        for i, (_, features) in enumerate(rows):
            for lag in range(1, min(self.horizon, len(rows)-i-1)+1):
                target = rows[i+lag][1]
                if not target or not features:
                    continue
                mass = self.gamma**(lag-1)
                self.prior[owner, None] += mass
                for b in target:
                    self.prior[owner, b] += mass/len(target)
                for a in features:
                    self.total[owner, a] += mass
                    for b in target:
                        self.count[owner, a][b] += mass/len(target)
        self.seen.update(refs)
        self.segments[key] = rows
        return True

    def predict(self, owner, cues):
        """Positive conditional log lift with Bayesian smoothing and support shrinkage."""
        cues = frozenset(cues)
        scores = Counter()
        for a in cues:
            n = self.total[owner, a]
            if n <= 0:
                continue
            for b, c in self.count.get((owner, a), {}).items():
                if b in cues:
                    continue
                prior = self.prior[owner, b]/self.prior[owner, None]
                conditional = (c+self.alpha*prior)/(n+self.alpha)
                lift = max(0., log(conditional/prior))
                scores[b] += lift*n/(n+self.alpha)/len(cues)
        return scores

    def recall(self, owner, cues, candidates, *, mode='temporal', limit=3, exclude=()):
        """All supplied eligible candidates compete, including exact cue matches.
        Caller must enforce candidate ownership/eligibility; research interface only.
        """
        if mode not in ('temporal', 'lexical') or limit < 1:
            raise ValueError('options')
        cues = frozenset(cues)
        predicted = self.predict(owner, cues) if mode == 'temporal' else {}
        excluded = set(exclude)
        scored = []
        for ref, features in candidates:
            if ref in excluded:
                continue
            f = frozenset(features)
            if not f:
                continue
            direct = len(cues & f)/len(cues | f)
            indirect = sum(predicted.get(b, 0.) for b in f)/len(f)
            score = max(direct, indirect)
            if score > 0:
                scored.append((ref, score))
        return sorted(scored, key=lambda x: (-x[1], x[0]))[:limit]

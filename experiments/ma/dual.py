"""T3 dual-channel experiment; typed features and fixed candidate snapshot."""
from bisect import bisect_left
from collections import Counter
from math import log


class DualMA:
    def __init__(self, owner, candidates, predictor):
        self.owner = owner
        self.rows = {}
        for o, ref, features in candidates:
            if o != owner:
                continue
            if ref in self.rows:
                raise ValueError('duplicate source')
            self.rows[ref] = frozenset(features)
        self.df = Counter(f for row in self.rows.values() for f in row)
        self.predictor = predictor
        self.null = None

    def raw(self, context, cue, features, exclude=()):
        query = frozenset(features)
        excluded = set(exclude)
        links = self.predictor.predict(self.owner, context, cue)
        n = len(self.rows)
        scores = {}
        for ref, row in self.rows.items():
            if ref in excluded:
                continue
            # One match per typed dimension; duplicate wording cannot boost it.
            dimensions = {}
            for f in row & query:
                dimension, sep, value = f.partition(':')
                if sep and dimension and value:
                    w = log((n+1)/(self.df[f]+1))
                    dimensions[dimension] = max(dimensions.get(dimension, 0), w)
            episode = sum(dimensions.values()) if len(dimensions)>=2 else 0.
            regular = sum(links[f]['score'] for f in row & links.keys())/max(1,len(row))
            scores[ref] = (episode, regular)
        return scores

    def calibrate(self, null_queries):
        """Null queries must be independent of evaluation and genuinely unrelated.
        Calibrate the maximum over all eligible candidates, not just one row.
        The predictor and corpus must be frozen until the next calibration.
        """
        maxima = [[], []]
        for context, cue, features in null_queries:
            scores = self.raw(context, cue, features)
            for i in range(2):
                maxima[i].append(max((v[i] for v in scores.values()), default=0.))
        if len(maxima[0]) < 39:
            raise ValueError('insufficient null calibration')
        self.null = tuple(tuple(sorted(x)) for x in maxima)

    def activate(self, context, cue, features, *, exclude=(), alpha=.05, limit=3, channels=(0,1)):
        if self.null is None or not 0 < alpha < 1 or not 1 <= limit <= 20:
            raise ValueError('activation options')
        channels = tuple(channels)
        if not channels or len(set(channels))!=len(channels) or not set(channels)<={0,1}:
            raise ValueError('channels')
        scores = self.raw(context, cue, features, exclude)
        results = []
        for ref, values in scores.items():
            ps = [1.,1.]
            for i in channels:
                s = self.null[i]
                if values[i]>0:
                    ps[i]=(1+len(s)-bisect_left(s,values[i]))/(1+len(s))
            combined=min(1.,len(channels)*min(ps))
            if combined<=alpha:
                results.append({'ref':ref,'p':combined,'channel_p':tuple(ps),
                                'raw':values})
        # Channel p-values share a scale; ties use a deterministic reference.
        return sorted(results,key=lambda r:(r['p'],r['ref']))[:limit]

"""T4: learn utility after admission, never learn from activation."""
from math import exp, isfinite


def sigmoid(x):
    return 1/(1+exp(-max(-40., min(40., x))))


class UtilityRanker:
    """Explicit labels only. Features in [0,1], fixed schema."""
    schema = ("goal_match", "novelty", "specificity", "echo", "context_conflict")

    def __init__(self):
        self.weights = [0.] * (len(self.schema)+1)
        self.trained = False

    def vector(self, features):
        x = [float(features[k]) for k in self.schema]
        if any(not isfinite(v) or not 0 <= v <= 1 for v in x):
            raise ValueError("invalid features")
        return [1.] + x

    def fit(self, labeled, *, steps=200, rate=.3, l2=.01):
        """Fit batch logistic utility from independently labeled candidates."""
        rows = [(self.vector(f), y) for f, y in labeled]
        if not rows or any(y not in (0,1) for _,y in rows):
            raise ValueError("labels")
        if len({y for _,y in rows}) != 2:
            raise ValueError("need positive and negative labels")
        w = [0.] * len(self.weights)
        for _ in range(steps):
            g = [0.] * len(w)
            for x,y in rows:
                e = sigmoid(sum(a*b for a,b in zip(w,x))) - y
                for j,v in enumerate(x):
                    g[j] += e*v
            w = [v-rate*(g[j]/len(rows)+(l2*v if j else 0.))
                 for j,v in enumerate(w)]
        self.weights = w
        self.trained = True

    def score(self, features):
        if not self.trained:
            raise ValueError("not fitted")
        return sigmoid(sum(a*b for a,b in zip(self.weights,self.vector(features))))

    def select(self, admitted, *, limit=1, threshold=.5, margin=.02):
        """Only gated candidates; utility does not override admission.
        Abstain on an ambiguous cutoff rather than prefer source IDs.
        """
        if limit < 1 or not 0 <= threshold <= 1 or not 0 <= margin <= 1:
            raise ValueError("options")
        rows = list(admitted)
        if len({r["ref"] for r in rows}) != len(rows):
            raise ValueError("duplicate candidate")
        scored = [(r["ref"],self.score(r["features"])) for r in rows]
        scored = sorted((r for r in scored if r[1]>=threshold),
                        key=lambda r: -r[1])
        if len(scored)>limit and scored[limit-1][1]-scored[limit][1]<=margin:
            boundary = scored[limit-1][1]
            return [r for r in scored[:limit] if r[1]-boundary>margin]
        return scored[:limit]

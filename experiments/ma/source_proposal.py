"""T7: text-only source proposals; never writes learning evidence."""
from collections import Counter
from math import log
import re


def features(text):
    chunks = re.findall(r'[\u3400-\u9fff]+|[a-z0-9]+', text.casefold())
    return frozenset(g for s in chunks for g in
                     ([s[i:i+2] for i in range(len(s)-1)]
                      if '\u3400' <= s[0] <= '\u9fff' else [s]))


class SourceProposer:
    """Frozen eligible historical candidates; IDs never used as features."""

    def __init__(self, rows):
        self.rows = {ref: features(text) for ref, text in rows.items()}
        self.df = Counter(t for row in self.rows.values() for t in row)

    def propose(self, text, *, exclude=(), threshold=.18, margin=.08):
        """Return an unverified text match or abstain, not a training label."""
        if not 0 <= threshold <= 1 or not 0 <= margin <= 1:
            raise ValueError("options")
        q = features(text)
        if not q or not self.rows:
            return None
        n = len(self.rows)
        weights = {t: log((n+1)/(self.df[t]+1))+1 for t in q}
        total = sum(weights.values())
        excluded = set(exclude)
        scores = []
        for ref, row in self.rows.items():
            if ref in excluded:
                continue
            shared = q & row
            score = sum(weights[t] for t in sorted(shared))/total
            scores.append((score, ref, shared))
        scores.sort(key=lambda item: -item[0])
        if not scores:
            return None
        score, ref, shared = scores[0]
        runner = scores[1][0] if len(scores)>1 else 0.
        if len(shared)<2 or score<threshold or score-runner<=margin:
            return None
        return {"ref":ref, "score":score, "gap":score-runner,
                "matched":sorted(shared), "status":"unverified"}

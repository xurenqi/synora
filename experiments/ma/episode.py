"""T6: source-grounded episode prediction. Isolated research prototype."""
from collections import Counter
from math import log
import re


def terms(text):
    chunks = re.findall(r'[\u3400-\u9fff]+|[a-z0-9]+', text.casefold())
    return {g for s in chunks for g in
            ([s[i:i+2] for i in range(len(s)-1)] if '\u3400' <= s[0] <= '\u9fff' else [s])}


class EpisodeMA:
    def __init__(self):
        self.rows = {}
        self.links = {}
        self.deleted = set()

    def observe(self, ref, text, previous=None, sources=()):
        """Sources are independently supplied historical references, not predictions."""
        if ref in self.deleted:
            raise ValueError("deleted source ID")
        sources = tuple(sorted(set(sources)))
        row = (text, previous, sources)
        if ref in self.rows:
            if self.rows[ref] != row:
                raise ValueError("conflicting replay")
            return False
        if previous is not None and previous not in self.rows:
            raise ValueError("unknown previous")
        if any(s not in self.rows for s in sources):
            raise ValueError("unknown source")
        self.rows[ref] = row
        if previous is not None and sources:
            self.links[ref] = (previous, sources)
        return True

    def activate(self, query, *, limit=3, exclude=(), min_support=2, margin=.05):
        """One query does not mutate memory. All recorded refs are candidates."""
        if limit < 1 or min_support < 1 or margin < 0:
            raise ValueError("options")
        q = terms(query)
        support = Counter()
        control = Counter()
        n = m = 0
        for previous, sources in self.links.values():
            match = bool(q & terms(self.rows[previous][0]))
            if match:
                n += 1
                support.update(sources)
            else:
                m += 1
                control.update(sources)
        if not n or not m:
            return []
        excluded = set(exclude)
        scored = []
        for ref in self.rows:
            if ref in excluded or support[ref] < min_support:
                continue
            effect = (support[ref]+1)/(n+2) - (control[ref]+1)/(m+2)
            if effect > 0:
                scored.append((ref, effect))
        scored.sort(key=lambda r: -r[1])
        if len(scored)>limit and scored[limit-1][1]-scored[limit][1]<=margin:
            cutoff = scored[limit-1][1]
            return [r for r in scored[:limit] if r[1]-cutoff>margin]
        return scored[:limit]

    def remove(self, ref):
        """Remove source and incident evidence; never leave a dangling reference."""
        if ref not in self.rows:
            return False
        del self.rows[ref]
        self.deleted.add(ref)
        self.links = {k:(p, tuple(s for s in ss if s!=ref))
                      for k,(p,ss) in self.links.items()
                      if k!=ref and p!=ref and any(s!=ref for s in ss)}
        # Existing immutable observations retain source IDs for replay checking.
        # Activation never dereferences removed IDs; deleted IDs must not be reused.
        return True

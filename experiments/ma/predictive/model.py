"""Single-owner, in-memory experiment for learning from ordered source turns.

Run from experiments/ma. A caller supplies the preceding source turn in the
same conversation, independently of anything a previous activation returned.
All timestamps are on one monotone clock, in the same units as half_life.
"""

import math
from collections import defaultdict
from dataclasses import dataclass

from ma import cues


@dataclass(frozen=True)
class Episode:
    text: str
    previous: str | None
    now: float
    terms: tuple[str, ...]


class ResearchMA:
    def __init__(self, half_life=30 * 86400.0, prior=2.0, continuation=0.7,
                 competition=0.35):
        if not all(math.isfinite(v) and v > 0 for v in (half_life, prior)):
            raise ValueError("half_life and prior must be finite and positive")
        if not all(0 <= v < 1 for v in (continuation, competition)):
            raise ValueError("continuation and competition must lie in [0, 1)")
        self.half_life = half_life
        self.prior = prior
        self.continuation = continuation
        self.competition = competition
        self.history = {}
        self.postings = defaultdict(list)
        self.source_counts = {}
        self.pair_counts = defaultdict(dict)
        self.background_counts = {}
        self.opportunities = (0.0, 0.0)
        self.last_time = -math.inf

    def _read(self, entry, now):
        if entry is None or entry[0] == 0:
            return 0.0
        value, stamp = entry
        return value * 2.0 ** (-(now - stamp) / self.half_life)

    def _add(self, counts, key, increment, now):
        counts[key] = (self._read(counts.get(key), now) + increment, now)

    def observe(self, ref, text, *, previous=None, now=0.0):
        """Append one original observation. Return False on an exact replay."""
        if not isinstance(ref, str) or not ref or not isinstance(text, str):
            raise ValueError("expected a nonempty ref and a text string")
        if not math.isfinite(now):
            raise ValueError("now must be finite")
        prior_episode = self.history.get(ref)
        if prior_episode is not None:
            if (text, previous, now) != (prior_episode.text, prior_episode.previous,
                                         prior_episode.now):
                raise ValueError("conflicting source ref")
            return False
        if now < self.last_time:
            raise ValueError("source timestamps must be nondecreasing")
        if previous is not None and previous not in self.history:
            raise ValueError("unknown preceding source ref")

        terms = cues(text)
        antecedents = self.history[previous].terms if previous is not None else ()
        self.history[ref] = Episode(text, previous, now, terms)
        self.last_time = now
        for term in terms:
            self.postings[term].append(ref)
        if not antecedents or not terms:
            return True

        share = 1.0 / len(terms)
        self.opportunities = (self._read(self.opportunities, now) + 1.0, now)
        for successor in terms:
            self._add(self.background_counts, successor, share, now)
        for source in antecedents:
            self._add(self.source_counts, source, 1.0, now)
            row = self.pair_counts[source]
            for successor in terms:
                self._add(row, successor, share, now)
        return True

    def _spread(self, seeds, now, hops, association):
        """Sum all discounted walks and trace the strongest single walk per term."""
        activity = dict(seeds)
        total = dict(seeds)
        strongest = {t: (v, (t,)) for t, v in seeds.items()}
        trace = dict(strongest)
        opportunities = self._read(self.opportunities, now)
        if not opportunities or not self.continuation:
            return total, trace

        background = {}
        transitions = {}
        for _ in range(hops):
            arrival = defaultdict(float)
            arrival_trace = {}
            for source, mass in activity.items():
                if source not in transitions:
                    links = []
                    count = self._read(self.source_counts.get(source), now)
                    for successor, pair in self.pair_counts.get(source, {}).items():
                        numerator = self._read(pair, now)
                        if association == "excess":
                            if successor not in background:
                                background[successor] = self._read(
                                    self.background_counts[successor], now)
                            # Keep an ubiquitous source's zero residual exact.
                            expected = (count / opportunities) * background[successor]
                            noise = 8 * max(math.ulp(numerator), math.ulp(expected))
                            numerator -= expected
                            if numerator <= noise:
                                continue
                        if numerator > 0:
                            weight = self.continuation * numerator / (count + self.prior)
                            if weight > 0:
                                links.append((successor, weight))
                    transitions[source] = links
                for successor, weight in transitions[source]:
                    contribution = mass * weight
                    if contribution <= 0:
                        continue
                    arrival[successor] += contribution
                    best_mass, prefix = strongest[source]
                    path_mass = best_mass * weight
                    best = arrival_trace.get(successor)
                    if best is None or path_mass > best[0]:
                        arrival_trace[successor] = (path_mass, prefix + (successor,))
            if not arrival:
                break
            for term, value in arrival.items():
                total[term] = total.get(term, 0.0) + value
                if term not in trace or arrival_trace[term][0] > trace[term][0]:
                    trace[term] = arrival_trace[term]
            activity, strongest = arrival, arrival_trace
        return total, trace

    def _compete(self, raw, idf):
        """Solve z = max(0, d - gamma K z) without materializing candidate pairs."""
        if len(raw) < 2 or not self.competition:
            return raw
        vectors = {}
        columns = defaultdict(float)
        for ref in raw:
            terms = self.history[ref].terms
            norm = math.sqrt(sum(idf(t) ** 2 for t in terms))
            vector = [(t, idf(t) / norm) for t in terms]
            vectors[ref] = vector
            for term, weight in vector:
                columns[term] += weight
        # The off-diagonal cosine kernel is nonnegative. Bound each row sum
        # by one so the simultaneous inhibition step is a contraction.
        scales = {ref: max(1.0, sum(w * columns[t] for t, w in vec) - 1.0)
                  for ref, vec in vectors.items()}
        z = raw
        tolerance = max(raw.values()) * 1e-10
        # ||z_next-z|| <= (1-gamma)*tol certifies fixed-point error <= tol.
        # The iteration budget also bounds work for experimental gamma near 1.
        for _ in range(128):
            columns = defaultdict(float)
            for ref, vec in vectors.items():
                for term, weight in vec:
                    columns[term] += weight * z[ref]
            updated = {}
            for ref, vec in vectors.items():
                neighbors = max(0.0, sum(w * columns[t] for t, w in vec) - z[ref])
                updated[ref] = max(0.0, raw[ref] - self.competition * neighbors / scales[ref])
            delta = max(abs(updated[ref] - z[ref]) for ref in raw)
            z = updated
            if delta <= (1.0 - self.competition) * tolerance:
                return z
        raise ArithmeticError("candidate competition exceeded its convergence budget")

    def activate(self, text, *, now=0.0, eligible=None, hops=2,
                 association="excess", inhibit=True, limit=3):
        """Return positive candidates. Only source observations change the model.

        eligible is an optional set of output references. All observations
        remain available as transition evidence. path is the largest single
        lexical walk into a candidate before inhibition, in chronological
        predictor direction. Other walks can contribute to the same raw_score.
        """
        if not isinstance(text, str) or not math.isfinite(now) or now < self.last_time:
            raise ValueError("expected text and a finite query time >= last source time")
        if not isinstance(hops, int) or hops < 0 or not isinstance(limit, int) or limit < 1:
            raise ValueError("hops must be a nonnegative integer and limit a positive integer")
        if association not in ("excess", "conditional"):
            raise ValueError("unknown association mode")
        allowed = None if eligible is None else frozenset(eligible)
        known = [term for term in cues(text) if term in self.postings]
        if not known:
            return []
        idfs = {}
        def idf(term):
            if term not in idfs:
                idfs[term] = math.log((len(self.history) + 1) / (len(self.postings[term]) + 0.5))
            return idfs[term]

        norm = sum(idf(t) for t in known)
        total, trace = self._spread({t: idf(t) / norm for t in known}, now, hops, association)
        raw = defaultdict(float)
        witness = {}
        for term, mass in total.items():
            feature = mass * idf(term)
            path_mass, path = trace[term]
            path_feature = path_mass * idf(term)
            for ref in self.postings[term]:
                if allowed is not None and ref not in allowed:
                    continue
                raw[ref] += feature
                if ref not in witness or path_feature > witness[ref][0]:
                    witness[ref] = (path_feature, path)
        for ref in raw:
            raw[ref] /= math.sqrt(len(self.history[ref].terms))
        scores = self._compete(raw, idf) if inhibit else raw
        ranked = sorted((ref for ref, score in scores.items() if score > 0),
                        key=lambda ref: (-scores[ref], ref))
        return [{"ref": ref, "score": scores[ref], "raw_score": raw[ref],
                 "path": list(witness[ref][1])} for ref in ranked[:limit]]

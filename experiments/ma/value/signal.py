"""Read-only open-archive signal, one observed history per instance."""
from collections import Counter, defaultdict
from math import log1p, sqrt

from ma import cues


def normalized(mass):
    total = sum(mass.values())
    return {k: v / total for k, v in mass.items() if v > 0} if total else {}


def token_mass(text):
    return normalized(dict.fromkeys(cues(text), 1))


def tv(left, right):
    return sum(abs(left.get(t, 0) - right.get(t, 0)) for t in left.keys() | right.keys()) / 2


class Archive:
    def __init__(self, history):
        self.words = {}
        self.children = defaultdict(list)
        self.conditional = defaultdict(Counter)
        for ref, parent, text in history:
            if ref in self.words or parent is not None and parent not in self.words:
                raise ValueError("expected unique refs and append-ordered source events")
            words = self.words[ref] = frozenset(cues(text))
            if parent is not None:
                self.children[parent].append(ref)
                for x in self.words[parent]:
                    self.conditional[x].update(normalized(dict.fromkeys(words, 1)))
        self.conditional = {x: normalized(counts) for x, counts in self.conditional.items()}
        df = Counter(t for words in self.words.values() for t in words)
        self.idf = {t: log1p((len(history) - n + .5) / (n + .5)) for t, n in df.items()}
        self.length = sum(map(len, self.words.values())) / max(len(history), 1)
        self.uniform = normalized(dict.fromkeys(self.words, 1))
        self.background = self.project(self.uniform)
        self.null = self.forecast(self.uniform)[1]

    def bm25(self, terms):
        scores = {}
        for ref, words in self.words.items():
            overlap = terms & words
            if overlap:
                length_norm = 1.2 * (.25 + .75 * len(words) / self.length)
                scores[ref] = 2.2 * sum(self.idf[t] for t in sorted(overlap)) / (1 + length_norm)
        return scores

    def project(self, weights):
        mass = Counter()
        for ref, p in weights.items():
            words = self.words[ref]
            for term in sorted(words):
                mass[term] += p / len(words)
        return mass

    def advance(self, weights):
        out = Counter()
        for ref, p in weights.items():
            children = self.children.get(ref, ())
            for child in children:
                out[child] += p / len(children)
        return out

    def forecast(self, seeds):
        first = self.advance(seeds)
        second = self.advance(first)
        walks = Counter({r: p / 2 for r, p in first.items()})
        walks.update({r: p / 4 for r, p in second.items()})
        mass = self.project(walks)
        missing = max(0, 1 - sum(mass.values()))
        mass.update({t: missing * p for t, p in self.background.items()})
        return walks, mass

    def signals(self, text, context):
        current, prior = set(cues(text)), set(cues(context))
        known = current | prior
        lexical = self.bm25(known)
        seed = normalized(lexical)
        walks, forecast = self.forecast(seed or self.uniform)
        activation = Counter(seed)
        if seed:
            activation.update(walks)
        previous = normalized(self.bm25(prior))
        prior_forecast = self.forecast(previous or self.uniform)[1]
        difference = {t: forecast[t] - self.null[t] for t in self.background}

        # Positive residual means the predicted next topic puts more mass on
        # the candidate's unmentioned features than an unconditional walk.
        gain, unmasked, novelty = {}, {}, {}
        for ref in activation:
            words = self.words[ref]
            gain[ref] = sum(difference[t] for t in sorted(words - known))
            unmasked[ref] = sum(difference[t] for t in sorted(words))
        for ref, s in lexical.items():
            words = self.words[ref]
            novelty[ref] = s * len(words - known) / len(words)
        ordinary = Counter()
        sources = sorted(known & self.conditional.keys())
        for x in sources:
            ordinary.update({y: p / len(sources) for y, p in self.conditional[x].items()})
        conditional = {r: sum(ordinary[t] for t in sorted(words)) / sqrt(len(words))
                       for r, words in self.words.items() if words}

        return {"bm25": lexical, "novel_bm25": novelty, "conditional_mle": conditional,
                "activation": dict(activation), "gain": gain, "unmasked_gain": unmasked}, {
                    "cue_mismatch_tv": tv(token_mass(text), prior_forecast),
                    "forecast_change_tv": tv(forecast, prior_forecast),
                    "forecast_vs_null_tv": tv(forecast, self.null),
                }


def ranked(scores):
    return sorted((r for r, s in scores.items() if s > 0), key=lambda r: (-scores[r], r))

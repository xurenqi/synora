"""T16: external observations update latent association predictions, synthetic only."""
from collections import deque
import math
import random

NODES = 4
WINDOW = 32
ALPHA = 0.5
PHASE = 800
SEEDS = 20


class Field:
    def __init__(self, contextual=True, window=WINDOW):
        self.contextual = contextual
        self.window = window
        self.rows = {}
        self.counts = {}

    def _key(self, context, layer, source):
        return (context if self.contextual else 0, layer, source)

    def transitions(self, cue, bridge, target):
        return ((0, cue, bridge), (1, bridge, target))

    def observe(self, context, cue, bridge, target, *, independent):
        # Independent origin is a caller-supplied experimental flag, not inferred.
        if not independent:
            return False
        for layer, source, dest in self.transitions(cue, bridge, target):
            k = self._key(context, layer, source)
            if k not in self.rows:
                self.rows[k] = deque()
                self.counts[k] = [0] * NODES
            q, counts = self.rows[k], self.counts[k]
            if len(q) == self.window:
                counts[q.popleft()] -= 1
            q.append(dest)
            counts[dest] += 1
        return True

    def distribution(self, context, layer, source):
        counts = self.counts.get(self._key(context, layer, source), [0]*NODES)
        denom = sum(counts) + NODES*ALPHA
        return [(x+ALPHA)/denom for x in counts]

    def predict(self, context, cue):
        a = self.distribution(context, 0, cue)
        p = [0.0]*NODES
        for bridge, w in enumerate(a):
            b = self.distribution(context, 1, bridge)
            for j in range(NODES):
                p[j] += w*b[j]
        # Query-local signal only. No raw history lookup or persistent activation.
        entropy = -sum(v*math.log2(v) for v in p)
        return p, entropy

    def snapshot(self):
        return tuple((k, tuple(self.rows[k]), tuple(self.counts[k]))
                     for k in sorted(self.rows))


class DirectField(Field):
    def transitions(self, cue, bridge, target):
        return ((0, cue, target),)

    def predict(self, context, cue):
        p = self.distribution(context, 0, cue)
        return p, -sum(v*math.log2(v) for v in p)


def sample(rng, changed):
    c = rng.randrange(NODES)
    ctx = rng.randrange(2)
    shift = 1 if ctx else 0
    if changed and ctx == 1:
        shift = 3
    bridge = (c+shift) % NODES
    if rng.random() < .10:
        bridge = rng.randrange(NODES)
    target = (bridge+1) % NODES
    if rng.random() < .10:
        target = rng.randrange(NODES)
    return ctx, c, bridge, target


def trial(seed, rate, drift):
    rng = random.Random(seed)
    models = {"context_frozen": Field(), "context_update": Field(),
              "pooled_update": Field(contextual=False),
              "direct_update": DirectField()}
    for _ in range(512):
        obs = sample(rng, False)
        for model in models.values():
            model.observe(*obs, independent=True)
    scores = {k: [[0.,0.,0.] for _ in range(3)]
              for k in (*models, "uniform")}
    for phase in range(3):
        for t in range(PHASE):
            obs = sample(rng, drift and phase == 1)
            ctx, cue, bridge, target = obs
            externally_seen = rng.random() < rate
            for k, totals in scores.items():
                if k == "uniform":
                    p, entropy = [1/NODES]*NODES, 2.
                else:
                    p, entropy = models[k].predict(ctx, cue)
                # Tied maxima receive fractional expected accuracy, no ID tie-break.
                winners = [j for j, v in enumerate(p) if abs(v-max(p)) < 1e-12]
                totals[phase][0] += (target in winners)/len(winners)
                totals[phase][1] -= math.log(p[target])
                totals[phase][2] += entropy
            # The next external episode arrives after prediction, whether or not
            # ACE would have requested retrieval. No query-driven learning.
            for k in ("context_update", "pooled_update", "direct_update"):
                models[k].observe(*obs, independent=externally_seen)
    return {k: [[v/PHASE for v in row] for row in rows]
            for k, rows in scores.items()}


def checks():
    a, b = Field(), Field()
    for _ in range(32):
        for c in range(NODES):
            a.observe(0,c,c,(c+1)%NODES,independent=True)
            b.observe(0,c,(c+2)%NODES,(c+3)%NODES,independent=True)
    # Identical concept marginals, distinct links, different prediction.
    assert max(range(NODES),key=lambda j:a.predict(0,0)[0][j]) == 1
    assert max(range(NODES),key=lambda j:b.predict(0,0)[0][j]) == 3
    before = a.snapshot()
    for _ in range(100):
        a.predict(0,0)
        a.predict(1,3)
        assert not a.observe(0,0,1,2,independent=False)
    assert a.snapshot() == before
    assert abs(sum(a.predict(1,3)[0])-1)<1e-12
    assert all(len(q)<=WINDOW for q in a.rows.values())
    print("paired linkage, read-only, unverified rejection, normalization, bounded window: PASS")


def main():
    checks()
    for drift, rate in ((False,1.),(True,1.),(True,.1),(True,0.)):
        trials = [trial(20261208+i,rate,drift) for i in range(SEEDS)]
        print("drift", drift, "external observation rate", rate)
        for k in trials[0]:
            means = [[sum(r[k][ph][j] for r in trials)/SEEDS
                      for j in range(3)] for ph in range(3)]
            print(k, "phase accuracy/logloss/entropy",
                  [[round(v,4) for v in row] for row in means])
        if rate == 0:
            assert all(r["context_frozen"]==r["context_update"] for r in trials)
    print("no-external-observation invariance: PASS")


if __name__ == "__main__":
    main()

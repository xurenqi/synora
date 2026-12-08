"""Matched synthetic histories for directed associative activation.

Run from experiments/ma with python -m predictive.benchmark. Output is JSON.
All design constants and seed namespaces are fixed here, including calibration.
"""
import argparse
import json
import math
import random
from collections import defaultdict
from dataclasses import dataclass
from statistics import mean

from ma import cues
from quality import QualityMA
from .model import ResearchMA


# All methods produce at most this many ranked suggestions per query.
DEPTH = 10
DETAILS = ("纸船卡在石缝", "印章掉进面团", "鞋带勾住风铃", "手套藏着栗子",
           "邮票粘在袖口", "口琴滚进草丛", "围巾挂上树枝", "木勺敲响杯沿")
PAIR_KINDS = ("one_hop", "two_hop", "frequent_valid")
VARIANTS = {
    "direct": {"hops": 0},
    "one_step": {"hops": 1},
    "conditional": {"association": "conditional"},
    "without_inhibition": {"inhibit": False},
    "excess": {},
}


@dataclass(frozen=True)
class Turn:
    ref: str
    text: str
    previous: str | None = None
    shuffled_previous: str | None = None


@dataclass(frozen=True)
class Query:
    key: str
    kind: str
    text: str
    gold: str | None


def world(seed, flipped):
    """Worlds differ only in which source refs replies point to and in the key."""
    rng = random.Random(seed)
    labels = [f"w{x:x}" for x in rng.sample(range(16**6), 20)]
    terminals, bridges, aliases = labels[:8], labels[8:10], labels[10:12]
    direct, frequent = labels[12:14], labels[14:16]
    hub, disconnected, accidental, other = labels[16:]
    turns = []

    def append(text, previous=None, shuffled_previous=None):
        ref = f"r{rng.getrandbits(80):020x}"
        turns.append(Turn(ref, text, previous, shuffled_previous))
        return ref

    # Assign details and ref order independently of target identity.
    details = rng.sample(DETAILS, len(DETAILS))
    targets = {}
    for i in rng.sample(range(8), 8):
        prefix = ("午后", "傍晚")[i % 2]
        targets[i] = append(f"{prefix} {terminals[i]} {details[i]}")

    def paired_block(sources, replies, swapped):
        sources_by_slot = {}
        for i in rng.sample(range(2), 2):
            sources_by_slot[i] = append(f"{hub} {sources[i]}")
        null_swap = rng.randrange(2)
        for j in rng.sample(range(2), 2):
            append(replies[j], sources_by_slot[j ^ swapped], sources_by_slot[j ^ null_swap])

    # Symmetric 20% crossover noise. Both orientations see the same finite draw.
    blocks = []
    for sources, replies, reversible in (
        (direct, terminals[:2], True), (aliases, bridges, True),
        (bridges, terminals[:2], False), (frequent, terminals[:2], True)
    ):
        for _ in range(rng.randint(2, 5)):
            noise = int(rng.random() < .20)
            blocks.append((sources, replies, noise ^ (int(flipped) if reversible else 0)))

    # Independence in the generating process, but just one observed chance pairing.
    blocks.append(((accidental, other), terminals[:2], rng.randrange(2)))
    rng.shuffle(blocks)
    for sources, replies, swapped in blocks:
        paired_block(sources, replies, swapped)

    append(disconnected)
    # Unlinked remarks also count in lexical document frequency. Only the first
    # frequent cue receives this padding. Its matched counterpart is a control.
    while sum(frequent[0] in t.text.split() for t in turns) / len(turns) <= .36:
        append(f"{frequent[0]} 路过")
    queries = []
    for kind, words in (("one_hop", direct), ("two_hop", aliases),
                        ("frequent_valid", frequent[:1])):
        for i, word in enumerate(words):
            gold = targets[i ^ int(flipped)]
            queries.append(Query(f"{kind}.{i}", kind, word, gold))
    for i in range(2):
        queries.append(Query(f"lexical.{i}", "lexical", details[i], targets[i]))
    for kind, prompt in (("familiar_disconnected", disconnected), ("global_hub", hub),
                         ("conflict", " ".join(direct)), ("accidental", accidental)):
        queries.append(Query(kind, kind, prompt, None))
    archive = set(targets.values())
    originals = {t.ref: t.text for t in turns}
    assert len(originals) == len(turns)
    assert all(set(cues(q.text)).isdisjoint(cues(originals[q.gold]))
               for q in queries if q.kind in PAIR_KINDS)
    return turns, archive, queries


class Models:
    def __init__(self, turns):
        self.predictor = ResearchMA()
        self.shuffled = ResearchMA()
        self.legacy = QualityMA()
        self.windows = QualityMA()
        self.originals = {t.ref: t.text for t in turns}
        self.auxiliary = set()
        for t in turns:
            self.predictor.observe(t.ref, t.text, previous=t.previous)
            self.shuffled.observe(t.ref, t.text, previous=t.shuffled_previous)
            self.legacy.observe("person", t.ref, t.text, 0)
            self.windows.observe("person", t.ref, t.text, 0)
            if t.previous is not None:
                # Adapter provides the same adjacent source pair to v0.2.
                # This changes its DF and graph degrees, so also report native v0.2.
                ref = "adj-" + t.ref
                self.windows.observe("person", ref, self.originals[t.previous] + " " + t.text, 0)
                self.auxiliary.add(ref)

    def run(self, text, allowed):
        for name, options in VARIANTS.items():
            yield name, self.predictor.activate(text, eligible=allowed, limit=DEPTH, **options)
        yield "rewired", self.shuffled.activate(text, eligible=allowed, limit=DEPTH)
        excluded = set(self.originals) - allowed if allowed is not None else set()
        yield "v0.2", self.legacy.activate("person", text, 0, exclude=excluded, limit=DEPTH)
        yield "v0.2_windows", self.windows.activate(
            "person", text, 0, exclude=excluded | self.auxiliary, limit=DEPTH
        )

    def close(self):
        self.legacy.db.close()
        self.windows.db.close()


@dataclass(frozen=True)
class Result:
    seed: int
    orientation: int
    key: str
    kind: str
    positive: bool
    score: float
    correct: bool
    rr: float


def evaluate(split, count):
    by_method = defaultdict(list)
    sizes = []
    for seed in range(count):
        first = None
        for orientation in (0, 1):
            turns, archive, queries = world(f"{split}/{seed}", orientation)
            signature = ([(t.ref, t.text, t.shuffled_previous) for t in turns], archive,
                         [(q.key, q.text) for q in queries])
            if orientation == 0:
                first = signature
                sizes.append(len(turns))
            else:
                assert first == signature
            models = Models(turns)
            try:
                for scope, allowed in (("archive", archive), ("open", None)):
                    for query in queries:
                        for method, rows in models.run(query.text, allowed):
                            refs = [row["ref"] for row in rows]
                            score = rows[0]["score"] if rows else 0.0
                            rank = refs.index(query.gold) + 1 if query.gold in refs else None
                            result = Result(seed, orientation, query.key, query.kind,
                                            query.gold is not None, score, rank == 1,
                                            1 / rank if rank else 0.0)
                            by_method[scope, method].append(result)
            finally:
                models.close()
    return by_method, sizes


def threshold(records):
    # Inclusive gate, require positive evidence. Tied objectives prefer fewer
    # false activations, then the stricter threshold. None means always abstain.
    npos = sum(r.positive for r in records)
    nneg = len(records) - npos
    tp = fp = 0
    best_value = (0, 0, math.inf)
    best_threshold = None
    groups = defaultdict(list)
    for r in records:
        if r.score > 0:
            groups[r.score].append(r)
    for cutoff in sorted(groups, reverse=True):
        for r in groups[cutoff]:
            tp += r.correct
            fp += not r.positive
        # Equivalent to maximizing half(correct/pos + 1 - false/neg).
        value = (tp * nneg - fp * npos, -fp, cutoff)
        if value > best_value:
            best_value, best_threshold = value, cutoff
    return best_threshold


def ratios(records, cutoff):
    fired = [r for r in records if cutoff is not None and r.score > 0 and r.score >= cutoff]
    positives = [r for r in records if r.positive]
    negatives = len(records) - len(positives)
    true = sum(r.correct for r in fired)
    return {
        "n_pos": len(positives), "n_neg": negatives, "fired": len(fired),
        "top1": sum(r.correct for r in positives) / len(positives) if positives else None,
        "mrr10": mean(r.rr for r in positives) if positives else None,
        "correct_activation": true / len(positives) if positives else None,
        "false_activation": sum(not r.positive for r in fired) / negatives if negatives else None,
        "precision": true / len(fired) if fired else None, "coverage": len(fired) / len(records),
    }


def paired(records):
    by_key = defaultdict(list)
    for r in records:
        if r.kind in PAIR_KINDS:
            by_key[r.seed, r.key].append(r.correct)
    by_seed = defaultdict(list)
    for (seed, key), hits in by_key.items():
        assert len(hits) == 2
        by_seed[seed].append(int(all(hits)))
    return [mean(by_seed[seed]) for seed in sorted(by_seed)]


def interval(values, draws):
    # Paired methods and both orientations are resampled as a single unit.
    rng = random.Random("world bootstrap v1")
    samples = sorted(mean(rng.choices(values, k=len(values))) for _ in range(draws))
    return {"estimate": mean(values), "p025": samples[math.floor(.025 * (draws - 1))],
            "p975": samples[math.ceil(.975 * (draws - 1))]}


def run(calibration_worlds, test_worlds, draws):
    calibration, _ = evaluate("calibration", calibration_worlds)
    cutoffs = {key: threshold(records) for key, records in calibration.items()}
    held, sizes = evaluate("held-out", test_worlds)
    report = {
        "design": "matched previous-ref crossover v1", "calibration_world_pairs": calibration_worlds,
        "test_world_pairs": test_worlds, "bootstrap_draws": draws, "rank_depth": DEPTH,
        "test_history_size_range": [min(sizes), max(sizes)], "archive_size": len(DETAILS),
        "cases_per_orientation": 11, "scopes": {},
    }
    for scope in ("archive", "open"):
        methods = {}
        full = paired(held[scope, "excess"])
        for (candidate_scope, method), records in held.items():
            if candidate_scope != scope:
                continue
            cutoff = cutoffs[scope, method]
            pair_scores = paired(records)
            kinds = sorted({r.kind for r in records})
            methods[method] = {
                "threshold": cutoff, "overall": ratios(records, cutoff),
                "both_worlds_top1": interval(pair_scores, draws),
                "excess_minus_method_both_worlds": interval(
                    [a - b for a, b in zip(full, pair_scores)], draws
                ),
                "by_kind": {k: ratios([r for r in records if r.kind == k], cutoff) for k in kinds},
            }
        report["scopes"][scope] = methods
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--calibration-worlds", type=int, default=8)
    parser.add_argument("--test-worlds", type=int, default=24)
    parser.add_argument("--bootstrap", type=int, default=1000)
    args = parser.parse_args()
    if min(args.calibration_worlds, args.test_worlds, args.bootstrap) < 1:
        parser.error("world counts and bootstrap draws must be positive")
    print(json.dumps(run(args.calibration_worlds, args.test_worlds, args.bootstrap),
                     ensure_ascii=False, indent=2, allow_nan=False))

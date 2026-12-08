"""Evaluate every query separately for both independently frozen ratings."""
import json
from collections import Counter
from math import log2
from statistics import mean

from .run import read
from .signal import ranked

EMPTY = ("-", 0, 0)


def ratings(items):
    return {q: {r: (rel, val, harm) for r, rel, val, harm in labels}
            for q, labels in items.items()}


def kappa(pairs):
    n = len(pairs)
    left, right = (Counter(p[i] for p in pairs) for i in range(2))
    chance = sum(left[k] * right[k] for k in left) / n**2
    observed = sum(a == b for a, b in pairs) / n
    return {"agreement": observed, "kappa": (observed - chance) / (1 - chance) if chance < 1 else None}


def at_k(pred, labels, k):
    chosen = [labels.get(ref, EMPTY) for ref in pred[:k]]
    ideal = sorted((v for _, v, _ in labels.values()), reverse=True)[:k]
    def dcg(values):
        return sum((2**v - 1) / log2(i + 2) for i, v in enumerate(values))
    denom = dcg(ideal)
    all_related = sum(rel != "-" for rel, _, _ in labels.values())
    return {
        "value_per_slot": sum(v for _, v, _ in chosen) / k,
        "ndcg": dcg(v for _, v, _ in chosen) / denom if denom else None,
        "related_recall": sum(rel != "-" for rel, _, _ in chosen) / all_related if all_related else None,
        "indirect_useful_slots": sum(rel == "a" and v > 0 for rel, v, _ in chosen) / k,
        "repeated_slots": sum(rel == "r" for rel, _, _ in chosen) / k,
        "semantic_slots": sum(rel == "s" for rel, _, _ in chosen) / k,
        "harm_slots": sum(h for _, _, h in chosen) / k,
        "any_harm": int(any(h for _, _, h in chosen)),
        "empty_slots": 1 - len(chosen) / k,
    }


def run():
    score_rows = read("scores.json")["rows"]
    judges = {j: ratings(read("labels_" + j + ".json")) for j in ("a", "b")}
    history = read("history.json")
    refs = {ref for ref, _, _ in history}
    for judge in judges.values():
        assert set(judge) == set(score_rows)
        assert all(labels.keys() <= refs for labels in judge.values())
    pairs = [(judges["a"][q].get(r, EMPTY), judges["b"][q].get(r, EMPTY))
             for q in score_rows for r in refs]
    agree = {axis: kappa([(a[i], b[i]) for a, b in pairs])
             for i, axis in enumerate(("relation", "value", "harm"))}
    # Positive agreement avoids counting the many obvious negatives.
    useful_a = {(q, r) for q, labels in judges["a"].items() for r, (_, v, _) in labels.items() if v}
    useful_b = {(q, r) for q, labels in judges["b"].items() for r, (_, v, _) in labels.items() if v}
    agree["useful_jaccard"] = len(useful_a & useful_b) / len(useful_a | useful_b)
    aggregate, details = {}, {}
    for name in next(iter(score_rows.values()))["scores"]:
        summary = {}
        details[name] = {}
        for j, judge in judges.items():
            cases = {}
            for q, data in score_rows.items():
                order = data["v02_order"] if name == "v02" else ranked(data["scores"][name])
                cases[q] = {str(k): at_k(order, judge[q], k) for k in (1, 3)}
            details[name][j] = cases
            summary[j] = {}
            for k in ("1", "3"):
                means = {}
                for metric in next(iter(cases.values()))[k]:
                    vals = [row[k][metric] for row in cases.values() if row[k][metric] is not None]
                    means[metric] = mean(vals) if vals else None
                summary[j][k] = means
        aggregate[name] = summary
    return {"agreement": agree, "methods": aggregate, "per_query": details}


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2, allow_nan=False))

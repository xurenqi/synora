"""Inference with the R1 reranker and development-set calibration."""

from pathlib import Path

import numpy as np

from .retrieval import (
    abstention_features,
    cognitive_feature_vector_v2,
    rank_weighted_rrf,
)

PARAMETERS = Path(__file__).with_name("r1_parameters.json")


def rank(case, params):
    ranked = rank_weighted_rrf(case, **params["rrf"])
    for item in ranked:
        features = cognitive_feature_vector_v2(item, item["score"])
        item["score"] = float(np.dot(features, params["weights"]))
    return sorted(ranked, key=lambda item: (-item["score"], item["id"]))


def assess(case, params, risk="1to1"):
    ranked = rank(case, params)
    probability, accepted = gate(case, ranked, params, risk)
    return ranked, probability, accepted


def gate(case, ranked, params, risk):
    if not ranked:
        return 0.0, False
    gate = params["gates"][risk]
    features = abstention_features(case, ranked)
    logit = np.dot(features, gate["weights"]) + gate["bias"]
    probability = float(np.exp(-np.logaddexp(0.0, -logit)))
    return probability, probability >= gate["threshold"]

"""Run from the repository root with PYTHONPATH=. and the BGE model directory as argv[1]."""

import json
import sys
from pathlib import Path

from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from rebuild.ma_runtime.encoder import BGESmallZhEmbedder
from rebuild.ma_runtime.ranker import PARAMETERS, assess, rank
from rebuild.ma_runtime.retrieval import (
    COG_V2_FEATURE_NAMES,
    abstention_features,
    signals,
)
from r1_data import build_r1_dataset


def main(model):
    dataset = build_r1_dataset()
    encoder = BGESmallZhEmbedder(model)
    summary = Path(__file__).with_name("outputs") / "r1_summary.json"
    frozen = json.loads(summary.read_text())["hyperparams"]
    fusion = frozen["MA_BGE_RRF"]
    weights = fusion["weights"]
    weights["BGE_QA_Context"] = weights.pop("BGE_Context")
    cognitive = frozen["MA_BGE_Cognitive_v2"]["effective_weights"]
    params = dict(
        rrf=fusion, weights=[cognitive[k] for k in COG_V2_FEATURE_NAMES], gates={}
    )
    for split in ("dev", "test"):
        cases = signals(dataset["histories"][split], dataset["queries"][split], encoder)
        if split == "dev":
            features, hits = [], []
            for case in cases:
                ranked = rank(case, params)
                features.append(abstention_features(case, ranked))
                hits.append(bool(ranked and ranked[0]["id"] in case["targets"]))
            scaler = StandardScaler().fit(features)
            for risk in ("1to1", "1to2"):
                config = frozen["Gated_Calibrated_" + risk]
                clf = LogisticRegression(C=config["C"], max_iter=1000, random_state=42)
                clf.fit(scaler.transform(features), hits)
                w = clf.coef_[0] / scaler.scale_
                params["gates"][risk] = dict(
                    weights=w.tolist(),
                    bias=float(clf.intercept_[0] - w @ scaler.mean_),
                    threshold=config["threshold"],
                )
            PARAMETERS.write_text(json.dumps(params, indent=2) + "\n")
        else:
            for risk in params["gates"]:
                correct = accepted = 0
                for case in cases:
                    ranked, _, ok = assess(case, params, risk)
                    accepted += ok
                    correct += bool(ok and ranked[0]["id"] in case["targets"])
                print(risk, len(cases), accepted, correct)


if __name__ == "__main__":
    main(sys.argv[1])

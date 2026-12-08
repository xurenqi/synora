"""Export the recommended zero-BGE R3 head using the frozen training partition."""

import json
from pathlib import Path

import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.preprocessing import StandardScaler
from sklearn.svm import LinearSVC

from r3_data import build_r3_dataset
from rebuild.ma_runtime import intent
from rebuild.ma_runtime.encoder import call_ma_bridge


def examples(ds, split):
    rows = ds["histories"][split]
    recs = ds["splits"][split]
    packet = call_ma_bridge(
        dict(
            rows=rows,
            queries=[dict(qid=r["qid"], q=r["text"], day=r["day"]) for r in recs],
            previous=[r["prev_ai"] for r in recs],
        )
    )
    indicators = [
        intent.grounding(q, packet["cuesByRow"], rows, r["day"], prev)
        for q, r, prev in zip(packet["results"], recs, packet["previousCues"])
    ]
    return (
        [r["text"] for r in recs],
        np.array([r["label_id"] for r in recs]),
        indicators,
    )


def main():
    ds = build_r3_dataset()
    texts, y, indicators = examples(ds, "train")
    vec = TfidfVectorizer(
        analyzer="char",
        ngram_range=(1, 3),
        min_df=2,
        sublinear_tf=True,
        max_features=6000,
    )
    x = vec.fit_transform(texts)
    svm = CalibratedClassifierCV(LinearSVC(C=3, random_state=42, max_iter=3000), cv=3)
    folds = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    oof = cross_val_predict(svm, x, y, cv=folds, method="predict_proba")
    g = np.column_stack((oof[:, 0], oof[:, 1:].max(axis=1), indicators))
    scaler = StandardScaler().fit(g)
    gate = LogisticRegression(C=0.1, random_state=42, max_iter=1000).fit(
        scaler.transform(g), y != 0
    )
    w = gate.coef_[0] / scaler.scale_
    heads = svm.fit(x, y).calibrated_classifiers_
    prefix = Path(intent.__file__).with_name("r3_parameters")
    np.savez_compressed(
        prefix.with_suffix(".npz"),
        weights=[h.estimator.coef_ for h in heads],
        intercepts=[h.estimator.intercept_ for h in heads],
        a=[[c.a_ for c in h.calibrators] for h in heads],
        b=[[c.b_ for c in h.calibrators] for h in heads],
        idf=vec.idf_,
        gate=w,
        bias=gate.intercept_[0] - w @ scaler.mean_,
    )
    prefix.with_suffix(".json").write_text(
        json.dumps(
            dict(
                labels=ds["labels"],
                threshold=0.675,
                vocabulary={k: int(v) for k, v in vec.vocabulary_.items()},
            ),
            ensure_ascii=False,
        )
    )
    from sklearn.metrics import f1_score

    texts, y, indicators = examples(ds, "test")
    predicted = [
        ds["labels"].index(intent.classify(t, g)[0]) for t, g in zip(texts, indicators)
    ]
    print("test macro-F1", f1_score(y, predicted, average="macro"))


if __name__ == "__main__":
    main()

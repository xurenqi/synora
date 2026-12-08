"""Frozen R3 calibrated character stance head and MA grounding gate."""

import json
from collections import Counter
from functools import lru_cache
from pathlib import Path

import numpy as np


def grounding(query_signals, cues, rows, day, previous_cues):
    query = query_signals["cues"]

    def overlap(other):
        words = set(other)
        return sum(word in words for word in query) / max(1, len(query))

    activation = query_signals["groundingA"]
    age = (day - activation[0]["day"]) * 24 if activation else 240
    recent = [r for r in rows if (day - r["day"]) * 24 <= 4]
    return [
        activation[0]["score"] if activation else 0,
        max((overlap(cues[r["id"]]) for r in rows), default=0),
        max((overlap(cues[r["id"]]) for r in recent), default=0),
        2 ** (-max(0, age) / 8),
        overlap(previous_cues),
    ]


@lru_cache(maxsize=1)
def parameters():
    prefix = Path(__file__).with_name("r3_parameters")
    with np.load(prefix.with_suffix(".npz")) as archive:
        arrays = dict(archive)
    return json.loads(prefix.with_suffix(".json").read_text()), arrays


def classify(text, indicators):
    meta, model = parameters()
    text = text.lower()
    counts = Counter(
        text[i : i + n] for n in (1, 2, 3) for i in range(len(text) - n + 1)
    )
    vocab = meta["vocabulary"]
    x = np.zeros(len(vocab))
    for word, count in counts.items():
        if word in vocab:
            i = vocab[word]
            x[i] = (1 + np.log(count)) * model["idf"][i]
    x /= max(1e-12, np.linalg.norm(x))
    margins = model["weights"] @ x + model["intercepts"]
    logits = -(model["a"] * margins + model["b"])
    p = np.exp(-np.logaddexp(0.0, -logits))
    stance = (p / p.sum(axis=1, keepdims=True)).mean(axis=0)
    features = [stance[0], max(stance[1:]), *indicators]
    z = features @ model["gate"] + model["bias"]
    confidence = float(np.exp(-np.logaddexp(0.0, -z)))
    label = 1 + int(stance[1:].argmax()) if confidence >= meta["threshold"] else 0
    return meta["labels"][label], confidence

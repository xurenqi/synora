"""Run from experiments/ma using python -m value.run --bge-dir PATH."""
import argparse
import hashlib
import json
import platform
import statistics
from pathlib import Path
from time import perf_counter_ns

from predictive import frozen_semantic as frozen
from predictive.model import ResearchMA
from quality import QualityMA
from .signal import Archive

ROOT = Path(__file__).resolve().parent


def read(name):
    return json.loads((ROOT / name).read_text())


def rotate_edges(history):
    # Preserve graph shape, per-level source and outcome marginals. Rotation
    # breaks pair identity. Visit new parents before their children.
    depths, groups = {}, {}
    for ref, parent, text in history:
        level = 0 if parent is None else depths[parent] + 1
        depths[ref] = level
        groups.setdefault(level, []).append((ref, parent, text))
    result = []
    for level, group in sorted(groups.items()):
        for i, (ref, parent, text) in enumerate(group):
            new_parent = group[(i + 1) % len(group)][1] if level else parent
            result.append((ref, new_parent, text))
    return result


class Encoder:
    def __init__(self, folder, history):
        import numpy as np
        import onnxruntime as ort
        import tokenizers

        for path, digest in frozen.FILES.items():
            if frozen.checksum(folder / Path(path).name) != digest:
                raise ValueError(f"wrong BGE asset: {path}")
        self.np = np
        config = ort.SessionOptions()
        config.inter_op_num_threads = config.intra_op_num_threads = 1
        self.session = ort.InferenceSession(str(folder / "model.onnx"), config,
                                            providers=["CPUExecutionProvider"])
        self.tokenizer = tokenizers.Tokenizer.from_file(str(folder / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=512)
        self.tokenizer.enable_padding(pad_id=self.tokenizer.token_to_id("[PAD]"), pad_token="[PAD]")
        self.refs = [r for r, _, _ in history]
        self.docs = self.encode([t for _, _, t in history])

    def encode(self, texts):
        return frozen.embeddings(texts, self.tokenizer, self.session, self.np)

    def scores(self, text):
        vec = self.encode([frozen.INSTRUCTION + text])[0]
        return dict(zip(self.refs, map(float, self.docs @ vec), strict=True))


def run(folder):
    history, queries = read("history.json"), read("queries.json")
    times = {}
    def timed(group, func, *args, **kwargs):
        start = perf_counter_ns()
        result = func(*args, **kwargs)
        times.setdefault(group, []).append((perf_counter_ns() - start) / 1e6)
        return result

    def fit(model):
        for ref, parent, text in history:
            if isinstance(model, QualityMA):
                model.observe("synthetic", ref, text, 0)
            else:
                model.observe(ref, text, previous=parent)
        return model

    index = timed("build_signal_family", Archive, history)
    shuffled = Archive(rotate_edges(history))
    encoder = timed("build_bge_including_load", Encoder, folder, history)
    legacy = timed("build_v02", lambda: fit(QualityMA()))
    predictive = timed("build_predictive", lambda: fit(ResearchMA()))
    rows = {}
    try:
        for key, q, c in queries:
            scores, diagnostics = timed("query_signal_family", index.signals, q, c)
            scores["rotated_gain"] = shuffled.signals(q, c)[0]["gain"]
            scores["query_only_gain"] = index.signals(q, "")[0]["gain"]
            text = c + " " + q
            scores["bge"] = timed("query_bge", encoder.scores, text)
            for name, call, args, kwargs in [
                ("v02", legacy.activate, ("synthetic", text, 0), {"limit": 20}),
                ("predictive", predictive.activate, (text,), {"limit": len(history)}),
                ("prior_conditional", predictive.activate, (text,), {
                    "limit": len(history), "association": "conditional"}),
            ]:
                result = timed("query_" + name, call, *args, **kwargs)
                # v0.2 applies diversity when ordering. Keep its native
                # position as well as its reported evidence score.
                scores[name] = {r["ref"]: r["score"] for r in result}
            rows[key] = {"scores": scores, "v02_order": list(scores["v02"]), "signals": diagnostics}
    finally:
        legacy.db.close()
    return {"rows": rows, "wall_ms": times, "median_ms": {k: statistics.median(v)
            for k, v in times.items()}, "python": platform.python_version(),
            "cpu": next((l.split(":", 1)[1].strip() for l in Path("/proc/cpuinfo")
                         .read_text().splitlines() if l.startswith("model name")), platform.machine()),
            "bge_assets": frozen.FILES, "data_sha256": {name: hashlib.sha256(
                (ROOT / name).read_bytes()).hexdigest() for name in ["history.json", "queries.json"]}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bge-dir", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.bge_dir), ensure_ascii=False, indent=2, allow_nan=False))

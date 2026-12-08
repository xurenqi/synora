"""Optional offline BGE control for the open-candidate Chinese dialogue challenge.

Run from the repository root with Python 3.12. Create /tmp/bge for the inputs.
Set up the optional runtime outside the repository, for example with
    uv pip install --target /tmp/bge/packages numpy==2.2.6 tokenizers==0.21.4 onnxruntime==1.22.1
Fetch the public assets once (the experiment itself has no network calls):
    base=https://huggingface.co/Xenova/bge-small-zh-v1.5/resolve/75c43b069aac4d136ba6bc1122f995fedcfd2781
    curl -fL "$base/onnx/model.onnx" -o /tmp/bge/model.onnx
    curl -fL "$base/tokenizer.json" -o /tmp/bge/tokenizer.json
Run
    OPENBLAS_NUM_THREADS=1 TOKENIZERS_PARALLELISM=false PYTHONPATH=/tmp/bge/packages \
    python -B experiments/ma/predictive/frozen_semantic.py --model-dir /tmp/bge

BAAI publishes the source weights under MIT. Xenova identifies this export's base
model as BAAI/bge-small-zh-v1.5. The encoder uses the documented query instruction,
first-token pooling, L2 normalization and cosine scoring. Nothing is fitted.
"""

import argparse
import hashlib
import json
import platform
import time
from pathlib import Path


BASE = "https://huggingface.co/BAAI/bge-small-zh-v1.5"
BASE_REVISION = "7999e1d3359715c523056ef9478215996d62a620"
EXPORT = "https://huggingface.co/Xenova/bge-small-zh-v1.5"
EXPORT_REVISION = "75c43b069aac4d136ba6bc1122f995fedcfd2781"
FILES = {
    "onnx/model.onnx": "69a0b846f4f116b5e6aabf9546ea6754d02264f3211a13a1bd69b31b8040749a",
    "tokenizer.json": "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26",
}
INSTRUCTION = "为这个句子生成表示以用于检索相关文章："


def checksum(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def embeddings(texts, tokenizer, session, np):
    vectors = []
    for offset in range(0, len(texts), 32):
        batch = tokenizer.encode_batch(texts[offset:offset + 32])
        features = {
            name: np.asarray([getattr(row, attribute) for row in batch], dtype=np.int64)
            for name, attribute in [("input_ids", "ids"), ("attention_mask", "attention_mask"),
                                    ("token_type_ids", "type_ids")]
        }
        hidden, = session.run(["last_hidden_state"], features)
        cls = hidden[:, 0, :]
        vectors.append(cls / np.linalg.norm(cls, axis=1, keepdims=True))
    return np.concatenate(vectors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True,
                        help="Local folder containing model.onnx and tokenizer.json")
    args = parser.parse_args()
    for remote_path, digest in FILES.items():
        path = args.model_dir / Path(remote_path).name
        if checksum(path) != digest:
            parser.error(f"Unexpected SHA-256 for {path}, expected {digest}")

    import numpy as np
    import onnxruntime as ort
    import tokenizers
    from dialogue_challenge import CASES, STORIES, dataset_digest, score_cases

    config = ort.SessionOptions()
    config.inter_op_num_threads = config.intra_op_num_threads = 1
    start = time.perf_counter()
    tokenizer = tokenizers.Tokenizer.from_file(str(args.model_dir / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=512)
    tokenizer.enable_padding(pad_id=tokenizer.token_to_id("[PAD]"), pad_token="[PAD]")
    session = ort.InferenceSession(str(args.model_dir / "model.onnx"), config,
                                   providers=["CPUExecutionProvider"])
    loaded = time.perf_counter()
    episodes = [entry for story in STORIES for entry in story]
    docs = embeddings([text for _, text in episodes], tokenizer, session, np)
    indexed = time.perf_counter()
    queries = embeddings([INSTRUCTION + text for _, text, _ in CASES], tokenizer, session, np)
    scores = queries @ docs.T
    rankings = {}
    rows = []
    for (name, _, target), similarities in zip(CASES, scores, strict=True):
        order = sorted(range(len(episodes)), key=lambda i: (-float(similarities[i]), episodes[i][0]))
        rankings[name] = [episodes[i][0] for i in order]
        rows.append({
            "case": name, "target": target,
            "target_rank": rankings[name].index(target) + 1 if target is not None else None,
            "top3": [{"ref": episodes[i][0], "cosine": round(float(similarities[i]), 6)}
                     for i in order[:3]],
        })
    ranked = time.perf_counter()
    # Canonical bytes include session boundaries, episode IDs, cue text, names and targets.
    fixture_bytes = json.dumps([STORIES, CASES], ensure_ascii=False,
                               separators=(",", ":")).encode("utf-8")
    result = {
        "base": f"{BASE}/tree/{BASE_REVISION}", "upstream_license": "MIT",
        "assets": {f"{EXPORT}/resolve/{EXPORT_REVISION}/{path}": digest
                   for path, digest in FILES.items()},
        "runtime": {"python": platform.python_version(), "machine": platform.machine(),
                    "numpy": np.__version__, "tokenizers": tokenizers.__version__,
                    "onnxruntime": ort.__version__, "providers": session.get_providers(),
                    "onnx_threads": 1, "batch_size": 32, "pooling": "L2-normalized FP32 CLS",
                    "query_prefix": INSTRUCTION, "score": "cosine; tie by episode ref"},
        "texts_labels_sha256": hashlib.sha256(fixture_bytes).hexdigest(),
        "dialogue_challenge_protocol_sha256": dataset_digest(),
        "episodes": len(episodes), "positive_cases": sum(t is not None for _, _, t in CASES),
        "negative_cases": sum(t is None for _, _, t in CASES),
        "metrics": score_cases(rankings), "cases": rows,
        "gate": "No abstention threshold; nearest neighbours are returned on every query.",
        "seconds": {"model_load": loaded - start, "encode_archive": indexed - loaded,
                    "encode_queries_and_rank": ranked - indexed},
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

"""Shared BGE-small-zh-v1.5 ONNX embedder, Okapi BM25, verbatim Node MA/DSH bridge,
and runtime environment capture for R1-R4 experiments.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import platform
import re
import resource
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Tuple

import numpy as np
import onnxruntime as ort
from huggingface_hub import hf_hub_download
from tokenizers import Tokenizer

BRIDGE_PATH = Path(__file__).resolve().parent / "ma_bridge.mjs"
DEFAULT_CACHE_DIR = Path(
    os.environ.get(
        "SYNORA_MA_MODEL_CACHE",
        "/home/antigravity/.cache/synora_ma_models/bge-small-zh-v1.5",
    )
)
BGE_REPO = "Xenova/bge-small-zh-v1.5"
BGE_QUERY_PREFIX = "为这个句子生成表示以用于检索相关文章："

# Chinese/alphanumeric tokenizer for standalone Okapi BM25 baseline
_TOKEN_RE = re.compile(r"[a-z0-9]+|[\u3400-\u9fff]+")
_BM25_STOP = {
    "的", "了", "吗", "呢", "啊", "吧", "呀", "着", "过", "是", "在", "有",
    "这", "那", "个", "什么", "怎么", "一下", "一点", "我们", "这个", "那个",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def call_ma_bridge(packet: dict, timeout: int = 120) -> dict:
    proc = subprocess.run(
        ["node", str(BRIDGE_PATH)],
        input=json.dumps(packet, ensure_ascii=False),
        text=True,
        capture_output=True,
        timeout=timeout,
        check=True,
    )
    return json.loads(proc.stdout)


def get_runtime_env(bge_model_path: Path | None = None) -> dict:
    import scipy
    import sklearn

    bridge_info = call_ma_bridge({"op": "info"})
    rss_kb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    env = {
        "python_version": sys.version.split()[0],
        "node_version": bridge_info["node_version"],
        "dsh_ma_sha256": bridge_info["dsh_ma_sha256"],
        "platform": platform.platform(),
        "processor": platform.processor() or platform.machine(),
        "cpu_count": os.cpu_count(),
        "numpy_version": np.__version__,
        "scipy_version": scipy.__version__,
        "sklearn_version": sklearn.__version__,
        "onnxruntime_version": ort.__version__,
        "bge_repo": BGE_REPO,
        "bge_query_prefix": BGE_QUERY_PREFIX,
        "process_peak_rss_mb": round(rss_kb / 1024.0, 2),
    }
    if bge_model_path and bge_model_path.exists():
        env["bge_onnx_file"] = str(bge_model_path.name)
        env["bge_onnx_sha256"] = sha256_file(bge_model_path)
    return env


class BGESmallZhEmbedder:
    """Deterministic CPU ONNX encoder for BAAI/bge-small-zh-v1.5 (512-d CLS + L2)."""

    def __init__(self, cache_dir: Path = DEFAULT_CACHE_DIR, threads: int = 2):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.tok_path = Path(
            hf_hub_download(
                repo_id=BGE_REPO,
                filename="tokenizer.json",
                local_dir=str(self.cache_dir),
            )
        )
        self.onnx_path = Path(
            hf_hub_download(
                repo_id=BGE_REPO,
                filename="onnx/model.onnx",
                local_dir=str(self.cache_dir),
            )
        )
        self.tokenizer = Tokenizer.from_file(str(self.tok_path))
        self.tokenizer.enable_truncation(max_length=256)
        self.tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads
        opts.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            str(self.onnx_path),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
        self._mem_cache: Dict[str, np.ndarray] = {}
        self.total_encoded = 0
        self.total_encode_ms = 0.0

    def encode(
        self,
        texts: Sequence[str],
        *,
        is_query: bool = False,
        batch_size: int = 32,
    ) -> np.ndarray:
        prefixed = [
            (BGE_QUERY_PREFIX + t) if is_query else t
            for t in texts
        ]
        missing_idx = [i for i, s in enumerate(prefixed) if s not in self._mem_cache]
        if missing_idx:
            t0 = time.perf_counter()
            unique_missing = list(dict.fromkeys(prefixed[i] for i in missing_idx))
            for start in range(0, len(unique_missing), batch_size):
                batch = unique_missing[start : start + batch_size]
                encs = self.tokenizer.encode_batch(batch)
                feeds = {
                    "input_ids": np.asarray([e.ids for e in encs], dtype=np.int64),
                    "attention_mask": np.asarray([e.attention_mask for e in encs], dtype=np.int64),
                    "token_type_ids": np.asarray([e.type_ids for e in encs], dtype=np.int64),
                }
                hidden = self.session.run(None, feeds)[0]
                cls = hidden[:, 0, :].astype(np.float32)
                norms = np.linalg.norm(cls, axis=1, keepdims=True)
                cls = cls / np.clip(norms, 1e-12, None)
                for s, v in zip(batch, cls):
                    self._mem_cache[s] = v
            self.total_encoded += len(unique_missing)
            self.total_encode_ms += (time.perf_counter() - t0) * 1000.0
        if not prefixed:
            return np.zeros((0, 512), dtype=np.float32)
        return np.stack([self._mem_cache[s] for s in prefixed], axis=0)


def tokenize_zh_bm25(text: str) -> List[str]:
    """Chinese char unigrams + bigrams + ASCII tokens for Okapi BM25."""
    tokens: List[str] = []
    for seg in _TOKEN_RE.findall(str(text or "").lower()):
        if "a" <= seg[0] <= "z" or "0" <= seg[0] <= "9":
            if seg not in _BM25_STOP:
                tokens.append(seg)
        else:
            for ch in seg:
                if ch not in _BM25_STOP:
                    tokens.append(ch)
            for i in range(len(seg) - 1):
                bg = seg[i : i + 2]
                if bg not in _BM25_STOP:
                    tokens.append(bg)
    return tokens


class OkapiBM25:
    """Standard Okapi BM25 lexical baseline (Robertson & Zaragoza, k1=1.5, b=0.75)."""

    def __init__(
        self,
        doc_ids: Sequence[str],
        doc_texts: Sequence[str],
        *,
        k1: float = 1.5,
        b: float = 0.75,
    ):
        self.doc_ids = list(doc_ids)
        self.k1 = k1
        self.b = b
        self.n = len(self.doc_ids)
        self.tfs: List[Counter] = []
        self.lens: List[int] = []
        self.df: Counter = Counter()
        for txt in doc_texts:
            toks = tokenize_zh_bm25(txt)
            tf = Counter(toks)
            self.tfs.append(tf)
            self.lens.append(len(toks))
            for tok in tf:
                self.df[tok] += 1
        self.avgdl = sum(self.lens) / max(1, self.n)

    def score_all(self, query: str) -> Dict[str, float]:
        q_toks = tokenize_zh_bm25(query)
        if not q_toks or not self.n:
            return {did: 0.0 for did in self.doc_ids}
        q_unique = list(dict.fromkeys(q_toks))
        out: Dict[str, float] = {}
        for did, tf, dl in zip(self.doc_ids, self.tfs, self.lens):
            s = 0.0
            denom_norm = self.k1 * (1.0 - self.b + self.b * dl / max(1.0, self.avgdl))
            for tok in q_unique:
                f = tf.get(tok, 0)
                if f <= 0:
                    continue
                df = self.df.get(tok, 0)
                idf = math.log((self.n - df + 0.5) / (df + 0.5) + 1.0)
                s += idf * (f * (self.k1 + 1.0)) / (f + denom_norm)
            out[did] = s
        return out

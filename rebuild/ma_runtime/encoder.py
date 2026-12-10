"""R1 CPU encoder and Okapi BM25 from the frozen MA experiments."""

from __future__ import annotations
import hashlib
import json
import math
import re
import subprocess
import time
from collections import Counter
from pathlib import Path
from typing import Dict, List, Sequence

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

BRIDGE_PATH = Path(__file__).with_name("signals.mjs")
BGE_QUERY_PREFIX = "为这个句子生成表示以用于检索相关文章："

# Chinese/alphanumeric tokenizer for standalone Okapi BM25 baseline
_TOKEN_RE = re.compile(r"[a-z0-9]+|[\u3400-\u9fff]+")
_BM25_STOP = {
    "的",
    "了",
    "吗",
    "呢",
    "啊",
    "吧",
    "呀",
    "着",
    "过",
    "是",
    "在",
    "有",
    "这",
    "那",
    "个",
    "什么",
    "怎么",
    "一下",
    "一点",
    "我们",
    "这个",
    "那个",
}


def call_ma_bridge(packet):
    import os
    if os.environ.get("SYNORA_MA_TOKENIZER","bigram")=="lexical":
        from .lexical_adapter import bridge_packet
        packet=bridge_packet(packet)
    result = subprocess.run(
        ["node", str(BRIDGE_PATH)],
        input=json.dumps(packet),
        capture_output=True,
        text=True,
        timeout=10,
        check=True,
    )
    return json.loads(result.stdout)


class BGESmallZhEmbedder:
    def __init__(self, cache_dir):
        cache_dir = Path(cache_dir)
        self.tok_path = cache_dir / "tokenizer.json"
        self.onnx_path = cache_dir / "onnx/model.onnx"
        with self.onnx_path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if digest != "69a0b846f4f116b5e6aabf9546ea6754d02264f3211a13a1bd69b31b8040749a":
            raise ValueError("BGE weights differ from the R1 calibration model")
        if (
            hashlib.sha256(self.tok_path.read_bytes()).hexdigest()
            != "48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26"
        ):
            raise ValueError("BGE tokenizer differs from the calibration vocabulary")
        threads = 2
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
        # Only one owner's live history per process, no persistence or raw text keys.
        self._history_owner = None
        self._history_vectors: Dict[bytes, np.ndarray] = {}
        self._history_allowed: set[bytes] = set()
        self.total_encoded = 0
        self.total_encode_ms = 0.0

    @staticmethod
    def _history_key(text):
        return hashlib.sha256(text.encode("utf-8")).digest()

    def begin_history(self, owner, rows):
        """Caller holds the unified inference lock. Revalidate the live input set."""
        self._mem_cache.clear()
        if owner != self._history_owner:
            self._history_vectors.clear()
            self._history_owner = owner
        by_id = {r["id"]: r for r in rows}
        allowed = set()
        for row in rows[-256:]:
            text = row["text"]
            allowed.add(self._history_key(text))
            parent = by_id.get(row["parent"])
            if parent is not None:
                allowed.add(self._history_key(parent["text"] + " " + text))
        self._history_allowed = allowed
        self._history_vectors = {k:v for k,v in self._history_vectors.items() if k in allowed}

    def warm_history_batch(self, rows, limit=8):
        """Pre-encode only current history documents, never a speculative query.

        Caller holds the same lock as normal retrieval and has called
        begin_history. Newest documents first; stop after a small batch.
        Parent combinations exactly match retrieval.signals.
        """
        by_id = {r["id"]: r for r in rows}
        missing = []
        seen = set()
        for row in reversed(rows[-256:]):
            text = row["text"]
            parent = by_id.get(row["parent"])
            for body in (text, parent["text"] + " " + text if parent else text):
                key = self._history_key(body)
                if (key in seen or key not in self._history_allowed
                        or key in self._history_vectors):
                    continue
                seen.add(key)
                missing.append(body)
                if len(missing) >= limit:
                    break
            if len(missing) >= limit:
                break
        if missing:
            self.encode(missing, is_query=False, batch_size=limit)
        return len(missing)

    def end_history(self):
        self._mem_cache.clear()
        self._history_allowed.clear()

    def encode(
        self,
        texts: Sequence[str],
        *,
        is_query: bool = False,
        batch_size: int = 32,
    ) -> np.ndarray:
        prefixed = [(BGE_QUERY_PREFIX + t) if is_query else t for t in texts]
        if not is_query and self._history_allowed:
            for s in prefixed:
                if s not in self._mem_cache:
                    key = self._history_key(s)
                    if key in self._history_allowed and key in self._history_vectors:
                        self._mem_cache[s] = self._history_vectors[key]
        missing_idx = [i for i, s in enumerate(prefixed) if s not in self._mem_cache]
        if missing_idx:
            t0 = time.perf_counter()
            unique_missing = list(dict.fromkeys(prefixed[i] for i in missing_idx))
            for start in range(0, len(unique_missing), batch_size):
                batch = unique_missing[start : start + batch_size]
                encs = self.tokenizer.encode_batch(batch)
                feeds = {
                    "input_ids": np.asarray([e.ids for e in encs], dtype=np.int64),
                    "attention_mask": np.asarray(
                        [e.attention_mask for e in encs], dtype=np.int64
                    ),
                    "token_type_ids": np.asarray(
                        [e.type_ids for e in encs], dtype=np.int64
                    ),
                }
                hidden = self.session.run(None, feeds)[0]
                cls = hidden[:, 0, :].astype(np.float32)
                norms = np.linalg.norm(cls, axis=1, keepdims=True)
                cls = cls / np.clip(norms, 1e-12, None)
                for s, v in zip(batch, cls):
                    self._mem_cache[s] = v
                    if not is_query and self._history_allowed:
                        key = self._history_key(s)
                        if key in self._history_allowed:
                            # Own the vector, not the whole intermediate batch.
                            self._history_vectors[key] = v.copy()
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

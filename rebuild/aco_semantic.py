"""Prompt-free frozen MiniRBT features for optional ACO candidate policies.

Runtime dependencies are ONNX Runtime, tokenizers and NumPy, not PyTorch.
The exporter runs separately on a machine with the approved build dependencies.
"""
from __future__ import annotations
import hashlib
import json
import math
import os
from functools import lru_cache
from pathlib import Path

FEATURE_ID="minirbt-h256-0ba7e5a-mean-l2-128-v1"
DIM=256
CHECKPOINT_SHA256="6728ca573fd5197f28198eb7e6119a76e4d5dc626f953fca8c0dc5ba2798f9fc"

def digest(path):
    with Path(path).open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()

def model_directory():
    return Path(os.environ.get("SYNORA_ACO_MINIRBT_DIR","/home/ubuntu/synora-aco-candidate/onnx"))

def normalize(values):
    if len(values)!=DIM or not all(math.isfinite(float(v)) for v in values):
        raise ValueError("invalid semantic features")
    norm=math.sqrt(sum(float(v)**2 for v in values))
    if not norm: raise ValueError("empty semantic features")
    return {i:float(v)/norm for i,v in enumerate(values) if v!=0}

def verify(directory):
    p=Path(directory)
    m=json.loads((p/"manifest.json").read_text(encoding="utf-8"))
    if m.get("feature_id")!=FEATURE_ID or m.get("source_sha256")!=CHECKPOINT_SHA256:
        raise ValueError("incompatible model manifest")
    for name in ("encoder.onnx","tokenizer.json"):
        if digest(p/name)!=m.get("files",{}).get(name):
            raise ValueError("MiniRBT artifact fingerprint mismatch")
    return p

@lru_cache(maxsize=1)
def _encoder(directory):
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer
    path=verify(directory)
    tokenizer=Tokenizer.from_file(str(path/"tokenizer.json"))
    tokenizer.enable_truncation(max_length=128)
    options=ort.SessionOptions()
    options.intra_op_num_threads=1
    options.inter_op_num_threads=1
    session=ort.InferenceSession(str(path/"encoder.onnx"),sess_options=options,providers=["CPUExecutionProvider"])
    if {i.name for i in session.get_inputs()}!={"input_ids","attention_mask","token_type_ids"}:
        raise ValueError("incompatible encoder inputs")
    return np,tokenizer,session

def features(text):
    np,tokenizer,session=_encoder(str(model_directory()))
    e=tokenizer.encode(text)
    feeds={k:np.asarray([v],dtype=np.int64) for k,v in (
        ("input_ids",e.ids),("attention_mask",e.attention_mask),("token_type_ids",e.type_ids))}
    vector=session.run(["embedding"],feeds)[0]
    if vector.shape!=(1,DIM): raise ValueError("invalid MiniRBT output")
    return normalize(vector[0].tolist())

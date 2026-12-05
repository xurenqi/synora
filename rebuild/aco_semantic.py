"""Frozen MiniRBT encoder for candidate ACO policies. No prompts or generation.

The original hashed policy remains compatible. Model files are local and the
official checkpoint digest is pinned; the pretrained encoder never trains.
"""
from __future__ import annotations

import hashlib
import math
import os
from functools import lru_cache
from pathlib import Path

FEATURE_ID="minirbt-h256-0ba7e5a-mean-l2-128-v1"
DIM=256
CHECKPOINT_SHA256="6728ca573fd5197f28198eb7e6119a76e4d5dc626f953fca8c0dc5ba2798f9fc"

def model_directory():
    return Path(os.environ.get("SYNORA_ACO_MINIRBT_DIR","/home/ubuntu/synora-aco-candidate/minirbt-h256"))

def normalize(values):
    if len(values)!=DIM or not all(math.isfinite(float(v)) for v in values):
        raise ValueError("invalid semantic features")
    norm=math.sqrt(sum(float(v)**2 for v in values))
    if not norm: raise ValueError("empty semantic features")
    return {i:float(v)/norm for i,v in enumerate(values) if v!=0}

@lru_cache(maxsize=1)
def _encoder(directory):
    # Import heavy dependencies only for selected semantic policies.
    import torch
    from transformers import BertModel, BertTokenizer
    path=Path(directory)
    weight=path/"pytorch_model.bin"
    if hashlib.file_digest(weight.open("rb"),"sha256").hexdigest()!=CHECKPOINT_SHA256:
        raise ValueError("MiniRBT checkpoint fingerprint mismatch")
    torch.set_num_threads(1)
    tokenizer=BertTokenizer.from_pretrained(str(path),local_files_only=True)
    model,info=BertModel.from_pretrained(str(path),local_files_only=True,
        add_pooling_layer=False,output_loading_info=True)
    if model.config.hidden_size!=DIM or model.config.num_hidden_layers!=6 or info.get("missing_keys") or info.get("mismatched_keys"):
        raise ValueError("incompatible MiniRBT checkpoint")
    model.eval()
    model.requires_grad_(False)
    return torch,tokenizer,model

def features(text):
    torch,tokenizer,model=_encoder(str(model_directory()))
    inputs=tokenizer(text,max_length=128,truncation=True,return_tensors="pt")
    with torch.inference_mode():
        hidden=model(**inputs).last_hidden_state
        mask=inputs["attention_mask"].unsqueeze(-1).to(hidden.dtype)
        vector=(hidden*mask).sum(1)/mask.sum(1).clamp(min=1)
    return normalize(vector[0].tolist())

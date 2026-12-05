"""Build a local ONNX encoder from the verified upstream MiniRBT checkpoint.

Run on an approved build machine, not the constrained production executor.
Dependencies: CPU torch >=2.6, transformers 4.x, onnx, onnxruntime, tokenizers.
Usage: python -m rebuild.aco_export SOURCE_DIRECTORY OUTPUT_DIRECTORY
"""
import argparse
import json
import shutil
import tempfile
from pathlib import Path
from .aco_semantic import FEATURE_ID,DIM,CHECKPOINT_SHA256,digest

def export(source,output):
    import torch
    import onnx
    import onnxruntime as ort
    import numpy as np
    from tokenizers import Tokenizer
    from transformers import BertModel,BertTokenizerFast
    source,output=Path(source),Path(output)
    if output.exists(): raise FileExistsError(output)
    if digest(source/"pytorch_model.bin")!=CHECKPOINT_SHA256:
        raise ValueError("official checkpoint checksum mismatch")
    config=json.loads((source/"config.json").read_text())
    if any(config.get(k)!=v for k,v in {"model_type":"bert","hidden_size":DIM,"num_hidden_layers":6,"num_attention_heads":8,"vocab_size":21128}.items()):
        raise ValueError("unexpected official model shape")
    torch.set_num_threads(1)
    tokenizer=BertTokenizerFast.from_pretrained(str(source),local_files_only=True)
    model,info=BertModel.from_pretrained(str(source),local_files_only=True,
        add_pooling_layer=False,output_loading_info=True,attn_implementation="eager")
    if info.get("missing_keys") or info.get("mismatched_keys"):
        raise ValueError("unexpected missing checkpoint weights")
    model.eval().requires_grad_(False)
    class Encoder(torch.nn.Module):
        def __init__(self,bert):
            super().__init__();self.bert=bert
        def forward(self,input_ids,attention_mask,token_type_ids):
            h=self.bert(input_ids=input_ids,attention_mask=attention_mask,token_type_ids=token_type_ids).last_hidden_state
            m=attention_mask.unsqueeze(-1).to(h.dtype)
            return (h*m).sum(1)/m.sum(1).clamp(min=1)
    encoder=Encoder(model).eval()
    output.parent.mkdir(parents=True,exist_ok=True)
    tmp=Path(tempfile.mkdtemp(prefix=".minirbt-",dir=output.parent))
    try:
        tokenizer.backend_tokenizer.save(str(tmp/"tokenizer.json"))
        examples=tokenizer("现在几点了",return_tensors="pt",max_length=128,truncation=True)
        keys=["input_ids","attention_mask","token_type_ids"]
        torch.onnx.export(encoder,tuple(examples[k] for k in keys),str(tmp/"encoder.onnx"),
            input_names=keys,output_names=["embedding"],opset_version=17,
            dynamic_axes={k:{0:"batch",1:"length"} for k in keys}|{"embedding":{0:"batch"}},
            dynamo=False)
        onnx.checker.check_model(str(tmp/"encoder.onnx"))
        opt=ort.SessionOptions();opt.intra_op_num_threads=1;opt.inter_op_num_threads=1
        session=ort.InferenceSession(str(tmp/"encoder.onnx"),sess_options=opt,providers=["CPUExecutionProvider"])
        tok=Tokenizer.from_file(str(tmp/"tokenizer.json"));tok.enable_truncation(max_length=128)
        max_error=0.0
        for s in ("你好","我们第一次说了什么？","现在东京几点","请独立复核答案","B站 / English","测"*150):
            t=tokenizer(s,return_tensors="pt",max_length=128,truncation=True)
            e=tok.encode(s);v={"input_ids":e.ids,"attention_mask":e.attention_mask,"token_type_ids":e.type_ids}
            for k in keys:
                if t[k][0].tolist()!=v[k]: raise ValueError("tokenization parity failed")
            with torch.inference_mode(): expected=encoder(*(t[k] for k in keys)).numpy()
            actual=session.run(["embedding"],{k:np.array([v[k]],dtype=np.int64) for k in keys})[0]
            if actual.shape!=(1,DIM) or not np.allclose(expected,actual,atol=1e-4,rtol=1e-4):
                raise ValueError("ONNX parity failed")
            max_error=max(max_error,float(np.max(np.abs(expected-actual))))
        manifest={"feature_id":FEATURE_ID,"source_sha256":CHECKPOINT_SHA256,
            "files":{n:digest(tmp/n) for n in ("encoder.onnx","tokenizer.json")},
            "parity_examples":6,"max_abs_error":max_error}
        (tmp/"manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
        tmp.rename(output)
        return manifest
    finally:
        if tmp.exists(): shutil.rmtree(tmp)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("source");p.add_argument("output")
    a=p.parse_args();print(json.dumps(export(a.source,a.output),indent=2))

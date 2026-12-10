"""Frozen V2 subset pilot: cross-encoder vs existing R1 and trained head.
Only synthetic records, no tuning on test. Run cross and baseline separately.
"""
import argparse,hashlib,json,time,resource
from pathlib import Path
import numpy as np
from train import features,metrics,calibrate

def main():
    p=argparse.ArgumentParser();p.add_argument("--mode",choices=["dev","test","baseline","report"],required=True);p.add_argument("--tail",action="store_true");p.add_argument("--v2",required=True);p.add_argument("--cross",required=True);p.add_argument("--cache",required=True);p.add_argument("--out",required=True);a=p.parse_args()
    root=Path(a.v2);out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    raw=(root/"data.jsonl").read_bytes();assert hashlib.sha256(raw).hexdigest()=="4068f0f0c568d4a2485779960b46f7a140486fe566fb2d723831345ff5aa3237"
    records=[json.loads(s) for s in raw.splitlines()]
    data={s:[r for r in records if r["id"].startswith(s+"-")][20 if a.tail else 0:None if a.tail else 20] for s in ("dev","test")}
    assert len(data["dev"])==(44 if a.tail else 20) and len(data["test"])==(60 if a.tail else 20)
    assert not a.tail or a.mode in data
    if a.mode in data:
        import onnxruntime as ort
        from tokenizers import Tokenizer
        assets=Path(a.cross);t=time.monotonic()
        opts=ort.SessionOptions();opts.intra_op_num_threads=1;opts.inter_op_num_threads=1
        opts.graph_optimization_level=ort.GraphOptimizationLevel.ORT_DISABLE_ALL
        opts.enable_cpu_mem_arena=False;opts.enable_mem_pattern=False
        opts.add_session_config_entry("session.disable_prepacking","1")
        s=ort.InferenceSession(str(assets/"model.onnx"),sess_options=opts,providers=["CPUExecutionProvider"])
        tok=Tokenizer.from_file(str(assets/"tokenizer.json"));tok.enable_truncation(max_length=128);tok.enable_padding(pad_id=1,pad_token="<pad>")
        scores=[];lat=[]
        for r in data[a.mode]:
            t0=time.monotonic();items=[(r["query"],c[0]) for c in r["candidates"]];vs=[]
            for i in range(0,len(items),4):
                enc=tok.encode_batch(items[i:i+4])
                feeds={n.name:np.asarray([getattr(e,{"input_ids":"ids","attention_mask":"attention_mask","token_type_ids":"type_ids"}[n.name]) for e in enc],dtype=np.int64) for n in s.get_inputs()}
                v=s.run(None,feeds)[0].reshape(-1);assert np.isfinite(v).all();vs.extend(v.tolist())
            assert len(vs)==len(items);scores.extend(vs);lat.append(time.monotonic()-t0)
        result=dict(scores=scores,elapsed=time.monotonic()-t,query_median_seconds=float(np.median(lat)),peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
        (out/(a.mode+".json")).write_text(json.dumps(result));print({k:v for k,v in result.items() if k!="scores"});return
    if a.mode=="baseline":
        from rebuild.ma_runtime.encoder import BGESmallZhEmbedder
        from train_v2 import r1_eval
        enc=BGESmallZhEmbedder(a.cache)
        model=np.load(root/"candidate.npz",allow_pickle=False)
        results={}
        for name,rows in data.items():
            pack=features(rows,enc);m=model["mean"];s=model["scale"];w=model["weights"];b=model["bias"]
            v2=np.clip((pack[0]-m)/s,-4,4)@w+b
            v2th=.13521611638557285
            results[name]={"cosine":metrics(pack[0][:,0],*pack[1:],.6457885503768921),"V2":metrics(v2,*pack[1:],v2th),"R1":r1_eval(rows,enc)}
        (out/"baseline.json").write_text(json.dumps(results));print(json.dumps(results));return
    results=json.loads((out/"baseline.json").read_text())
    packs={}
    for name,rows in data.items():
        y=[];g=[];k=[]
        for r in rows:
            start=len(y)
            for c in r["candidates"]:y.append(c[1]);k.append(c[2])
            g.append(np.arange(start,len(y)))
        r=json.loads((out/(name+".json")).read_text());scores=np.array(r["scores"])
        assert len(scores)==len(y)
        packs[name]=(scores,np.array(y),g,k)
        results[name]["cross_resource"]={k:v for k,v in r.items() if k!="scores"}
    threshold=calibrate(*packs["dev"][:3])
    for name,pack in packs.items():results[name]["cross"]=metrics(*pack,threshold)
    (out/"comparison.json").write_text(json.dumps(results,indent=2));print(json.dumps(results))
if __name__=="__main__":main()

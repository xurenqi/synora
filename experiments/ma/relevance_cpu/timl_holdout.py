"""Canonical-pool retrieval pilot on TimlMemBench 1.0.0, CC BY 4.0.
Source: https://github.com/lyirs/TimlMemBench ; Li et al., EMNLP Findings 2026.
Official zh question blob ce53ad03a19e4856342946566dcede43717ba140;
splits blob d15e0f889b43c0604fd6d2923c379feb6041784d.
First four official holdout worlds, all their holdout questions.
Projection: original prompt/content, local IDs; gold/forbidden only used by scorer.
Not the official QA or raw-native governance score.
"""
import argparse,hashlib,json,time,resource
from pathlib import Path
import numpy as np

HASHES=["06aa8113093a082f5347a86199f27b09b648d91ab8eef070521fb70704ee9df0","95768a5678570906ce6575f078e803cfafdf1b97cacfc7ab711fea9103a5b434","48af1131a5d7f940eddce5c827f364446bdf434c9464530315e6df2a0e1dfc8a","4bd12c1df242df54e4ccdb3743e18d3926308ebde6033318527c83242efc0c8e"]

def load(root):
    data=[]
    for i,h in enumerate(HASHES):
        raw=(root/f"world{i}.json").read_bytes();assert hashlib.sha256(raw).hexdigest()==h
        w=json.loads(raw)
        for q in w["questions"]:
            ids=q["candidates"];assert len(set(ids))==len(ids)
            assert set(q["gold"]+q["forbidden"])<=set(ids)
            data.append((w["world"],q,[w["docs"][i] for i in ids]))
    assert len(data)==30 and sum(len(x[2]) for x in data)==232
    return data

def summarize(results):
    eligible=[r for r in results if r["gold"] and not r["unanswerable"]]
    restricted=[r for r in results if r["forbidden"]]
    def avg(rows,fn):return sum(fn(r) for r in rows)/len(rows) if rows else None
    def calc(rows):
        return dict(n=len(rows),hit1=avg(rows,lambda r:bool(set(r["rank"][:1])&set(r["gold"]))),
                    hit3=avg(rows,lambda r:bool(set(r["rank"][:3])&set(r["gold"]))),
                    complete3=avg(rows,lambda r:set(r["gold"])<=set(r["rank"][:3])),
                    recall3=avg(rows,lambda r:len(set(r["gold"])&set(r["rank"][:3]))/len(r["gold"])),
                    mrr=avg(rows,lambda r:next((1/(i+1) for i,x in enumerate(r["rank"]) if x in r["gold"]),0)))
    return dict(answerable=calc(eligible),forbidden_n=len(restricted),
                forbidden_at1=avg(restricted,lambda r:bool(set(r["rank"][:1])&set(r["forbidden"]))),
                forbidden_at3=avg(restricted,lambda r:bool(set(r["rank"][:3])&set(r["forbidden"]))),
                unanswerable=sum(r["unanswerable"] for r in results),
                by_kind={k:calc([r for r in eligible if r["kind"]==k]) for k in sorted({r["kind"] for r in eligible})})

def main():
    p=argparse.ArgumentParser();p.add_argument("--mode",choices=["baseline","cross"],required=True);p.add_argument("--data",required=True);p.add_argument("--cache",required=True);p.add_argument("--v2",required=True);p.add_argument("--cross",required=True);p.add_argument("--out",required=True);a=p.parse_args()
    data=load(Path(a.data));t=time.monotonic();lat=[];result={}
    if a.mode=="baseline":
        from rebuild.ma_runtime.encoder import BGESmallZhEmbedder
        from rebuild.ma_runtime.retrieval import signals
        from rebuild.ma_runtime.ranker import rank,PARAMETERS
        enc=BGESmallZhEmbedder(a.cache);params=json.loads(PARAMETERS.read_text());head=np.load(a.v2,allow_pickle=False)
        for world,q,docs in data:
            start=time.monotonic();ids=q["candidates"];prompt=q["query"]
            v=enc.encode([prompt],is_query=True)[0];d=enc.encode(docs);cos=d@v
            x=np.column_stack((cos,d*v,np.abs(d-v)))
            z=np.clip((x-head["mean"])/head["scale"],-4,4);trained=z@head["weights"]+head["bias"]
            rows=[dict(id=str(i),text=txt,parent="",day=1.) for i,txt in zip(ids,docs)]
            case=signals(rows,[dict(qid=q["id"],q=prompt,day=2.,visible=[])],enc,top_k=len(rows))[0]
            rr=[int(x["id"]) for x in rank(case,params)]
            scores={"BGE":[ids[i] for i in np.argsort(-cos,kind="stable")],"V2":[ids[i] for i in np.argsort(-trained,kind="stable")],"R1":rr}
            for name,ranks in scores.items():result.setdefault(name,[]).append(dict(id=q["id"],world=world,kind=q["kind"],gold=q["gold"],forbidden=q["forbidden"],unanswerable=q["unanswerable"],rank=ranks))
            lat.append(time.monotonic()-start)
    else:
        import onnxruntime as ort
        from tokenizers import Tokenizer
        assets=Path(a.cross)
        opts=ort.SessionOptions();opts.intra_op_num_threads=1;opts.inter_op_num_threads=1
        opts.graph_optimization_level=ort.GraphOptimizationLevel.ORT_DISABLE_ALL
        opts.enable_cpu_mem_arena=False;opts.enable_mem_pattern=False;opts.add_session_config_entry("session.disable_prepacking","1")
        s=ort.InferenceSession(str(assets/"model.onnx"),sess_options=opts,providers=["CPUExecutionProvider"])
        tok=Tokenizer.from_file(str(assets/"tokenizer.json"));tok.enable_truncation(max_length=128);tok.enable_padding(pad_id=1,pad_token="<pad>")
        for world,q,docs in data:
            start=time.monotonic();items=[(q["query"],d) for d in docs];scores=[]
            for i in range(0,len(items),4):
                es=tok.encode_batch(items[i:i+4]);feeds={n.name:np.asarray([getattr(e,{"input_ids":"ids","attention_mask":"attention_mask","token_type_ids":"type_ids"}[n.name]) for e in es],dtype=np.int64) for n in s.get_inputs()}
                v=s.run(None,feeds)[0].reshape(-1);assert np.isfinite(v).all();scores.extend(v.tolist())
            ranks=[q["candidates"][i] for i in np.argsort(-np.array(scores),kind="stable")]
            result.setdefault("cross",[]).append(dict(id=q["id"],world=world,kind=q["kind"],gold=q["gold"],forbidden=q["forbidden"],unanswerable=q["unanswerable"],rank=ranks))
            lat.append(time.monotonic()-start)
    for name,rows in result.items():
        assert len(rows)==30 and all(len(r["rank"])==len(set(r["rank"])) for r in rows)
    report=dict(metrics={n:summarize(rows) for n,rows in result.items()},elapsed_seconds=time.monotonic()-t,median_query_seconds=float(np.median(lat)),peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    out=Path(a.out);out.mkdir(parents=True,exist_ok=True);(out/(a.mode+"_ranks.json")).write_text(json.dumps(result));(out/(a.mode+"_report.json")).write_text(json.dumps(report,indent=2));print(json.dumps(report))
if __name__=="__main__":main()

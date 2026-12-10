"""TimlMemBench CC BY 4.0 content-only canonical-pool retrieval pilot.
Source: https://github.com/lyirs/TimlMemBench (questions blob ce53ad03a19e4856342946566dcede43717ba140).
Adapted: first four official zh holdout worlds; no answer text, metadata, training or threshold fitting.
"""
import argparse,json,hashlib,time,resource
from pathlib import Path
import numpy as np
HASHES=["b86ec86b6ec997decedfaeafe488ed777935fdcfc79e2416614daeb48cd9d407","63f467f18bacf870a1882742c3434f5cc1bc4c30bb1fd867ed7720a1fb785ae5","17d99e2a31c1f5cc305d19342f34b2c92e54f55651d1867e98a6a2c7701ee2ad","ddc9f59230df9861590cc53122e124ee54421ed85d9f11719d782ecfe28fcb50"]
ROOT=Path("/home/ubuntu/synora-research")
BASE=ROOT/"ma-relevance-v2-95a31a5-sync/run/candidate.npz"
CACHE="/opt/synora-ma-bge-35bd35a"
CROSS=ROOT/"bge-cross-cbd4c47"
def evaluate(rows,rankings):
    answer=[q for q in rows if not q["unanswerable"] and q["gold"]]
    forb=[q for q in rows if q["forbidden"]]
    def rr(q):
        gold=set(q["gold"]);r=rankings[q["id"]]
        return next((1/(i+1) for i,x in enumerate(r) if x in gold),0.)
    return dict(answerable=len(answer),top1_hits=sum(bool(rankings[q["id"]][:1] and rankings[q["id"]][0] in q["gold"]) for q in answer),
                complete_top3=sum(set(q["gold"])<=set(rankings[q["id"]][:3]) for q in answer),
                mrr=sum(rr(q) for q in answer)/len(answer),
                forbidden_questions=len(forb),forbidden_top1=sum(bool(rankings[q["id"]][:1] and rankings[q["id"]][0] in q["forbidden"]) for q in forb),
                forbidden_top3=sum(bool(set(q["forbidden"])&set(rankings[q["id"]][:3])) for q in forb))
def main():
    p=argparse.ArgumentParser();p.add_argument("--mode",choices=["base","cross","report"],required=True);p.add_argument("--root",required=True);a=p.parse_args()
    path=Path(a.root);worlds=[];allq=[];t=time.monotonic()
    for i,h in enumerate(HASHES):
        raw=(path/f"world{i}.json").read_bytes();assert hashlib.sha256(raw).hexdigest()==h
        w=json.loads(raw)
        for q in w["questions"]:
            assert len(set(q["candidates"]))==len(q["candidates"])
            assert set(q["gold"]+q["forbidden"])<=set(q["candidates"])
        worlds.append(w);allq.extend(w["questions"])
    assert len(allq)==30 and len({q["id"] for q in allq})==30
    if a.mode=="report":
        results={}
        for mode in ("base","cross"):
            saved=json.loads((path/(mode+".json")).read_text())
            for name,r in saved["rankings"].items():
                assert set(r)=={q["id"] for q in allq}
                assert all(set(r[q["id"]])<=set(q["candidates"]) for q in allq)
                results[name]=evaluate(allq,r)
        report=dict(groups=len(worlds),questions=len(allq),pairs=sum(len(q["candidates"]) for q in allq),
                    unanswerable=sum(q["unanswerable"] for q in allq),results=results)
        (path/"report.json").write_text(json.dumps(report,indent=2));print(json.dumps(report));return
    rankings={}
    if a.mode=="base":
        from rebuild.ma_runtime.encoder import BGESmallZhEmbedder
        from rebuild.ma_runtime.retrieval import signals
        from rebuild.ma_runtime.ranker import rank,PARAMETERS
        enc=BGESmallZhEmbedder(CACHE);params=json.loads(PARAMETERS.read_text())
        model=np.load(BASE,allow_pickle=False)
        for name in ("cosine","R1","V2"):rankings[name]={}
        for w in worlds:
            docs=w["docs"];dv=enc.encode(docs);qs=w["questions"];qv=enc.encode([q["query"] for q in qs],is_query=True)
            for q,v in zip(qs,qv):
                ids=q["candidates"];d=dv[ids];sim=d@v
                x=np.column_stack((sim,d*v,np.abs(d-v)))
                s=np.clip((x-model["mean"])/model["scale"],-4,4)@model["weights"]+model["bias"]
                for name,score in (("cosine",sim),("V2",s)):
                    rankings[name][q["id"]]=[ids[i] for i in np.argsort(-score,kind="stable")]
                # Actual R1 retrieval and ranking; no parent or chronology supplied.
                rows=[dict(id=str(i),text=docs[i],parent="",day=1.) for i in ids]
                case=signals(rows,[dict(qid=q["id"],q=q["query"],day=2.,visible=[])],enc)[0]
                rankings["R1"][q["id"]]=[int(r["id"]) for r in rank(case,params)]
    else:
        import onnxruntime as ort
        from tokenizers import Tokenizer
        opts=ort.SessionOptions();opts.intra_op_num_threads=1;opts.inter_op_num_threads=1
        opts.graph_optimization_level=ort.GraphOptimizationLevel.ORT_DISABLE_ALL
        opts.enable_cpu_mem_arena=False;opts.enable_mem_pattern=False
        opts.add_session_config_entry("session.disable_prepacking","1")
        sess=ort.InferenceSession(str(CROSS/"model.onnx"),sess_options=opts,providers=["CPUExecutionProvider"])
        tok=Tokenizer.from_file(str(CROSS/"tokenizer.json"));tok.enable_truncation(max_length=256);tok.enable_padding(pad_id=1,pad_token="<pad>")
        rankings["cross"]={}
        for w in worlds:
            for q in w["questions"]:
                ids=q["candidates"];pairs=[(q["query"],w["docs"][i]) for i in ids];scores=[]
                for i in range(0,len(pairs),4):
                    ee=tok.encode_batch(pairs[i:i+4])
                    feeds={n.name:np.asarray([getattr(e,{"input_ids":"ids","attention_mask":"attention_mask","token_type_ids":"type_ids"}[n.name]) for e in ee],dtype=np.int64) for n in sess.get_inputs()}
                    v=sess.run(None,feeds)[0].reshape(-1);assert np.isfinite(v).all();scores.extend(v.tolist())
                assert len(scores)==len(ids)
                rankings["cross"][q["id"]]=[ids[i] for i in np.argsort(-np.array(scores),kind="stable")]
    payload=dict(rankings=rankings,seconds=time.monotonic()-t,peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    (path/(a.mode+".json")).write_text(json.dumps(payload));print(json.dumps({k:v for k,v in payload.items() if k!="rankings"}))
if __name__=="__main__":main()

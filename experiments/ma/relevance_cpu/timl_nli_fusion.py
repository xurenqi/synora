"""NLI auxiliary rerank on official Timl train/dev only.
CC BY 4.0 data attribution: https://github.com/lyirs/TimlMemBench.
No gold in query rewriting or inference. Keep baseline outside top 5.
"""
import argparse,json,hashlib,re,time
from pathlib import Path
import numpy as np

def hypothesis(q):
    q=q.strip().rstrip("？?").strip()
    if re.search("如果|假如|假设|为什么|什么|哪些|哪个|哪种|怎么|如何|多少|多久|何时|哪里|哪儿|谁|还是|或者",q):return None
    marks={"是否":"","能不能":"能","可不可以":"可以","应不应该":"应该","该不该":"该","会不会":"会","有没有":"有"}
    hits=[m for m in marks if m in q]
    if len(hits)==1 and q.count(hits[0])==1 and "吗" not in q:return q.replace(hits[0],marks[hits[0]],1)
    if not hits and q.endswith("吗") and q.count("吗")==1 and len(q)>2:return q[:-1]
    return None

def baseline(root,out):
    from timl_train import H,read
    from rebuild.ma_runtime.encoder import BGESmallZhEmbedder
    enc=BGESmallZhEmbedder("/opt/synora-ma-bge-35bd35a")
    for split in ("train","dev"):
        rs=read(root,split,enc);items=[];index=0
        for i,h in enumerate(H[split]):
            b=(root/f"{split}{i}.json").read_bytes();assert hashlib.sha256(b).hexdigest()==h
            w=json.loads(b)
            for q in w["questions"]:
                qid,x,base,g,f=rs[index];index+=1;assert qid==q["id"]
                order=np.argsort(-base,kind="stable").tolist();hyp=hypothesis(q["query"])
                items.append(dict(id=qid,world=i,hyp=hyp,docs=[w["docs"][j] for j in q["candidates"]],base=base.tolist(),gold=g.tolist(),forbidden=f.tolist(),order=order))
        assert index==len(rs)
        (out/f"{split}_base.json").write_text(json.dumps(items,ensure_ascii=False))
        print(split,len(items),"eligible",sum(r["hyp"] is not None for r in items),flush=True)

def infer(out,split,modeldir):
    import torch
    from transformers import BertConfig,BertForSequenceClassification,BertTokenizer
    torch.set_num_threads(1);torch.set_num_interop_threads(1)
    c=BertConfig.from_json_file(str(modeldir/"config.json"));c._attn_implementation="eager"
    assert {int(k):v.lower() for k,v in c.id2label.items()}=={0:"contradiction",1:"neutral",2:"entailment"}
    state=torch.load(modeldir/"pytorch_model.bin",map_location="cpu",weights_only=True,mmap=True)
    with torch.device("meta"):m=BertForSequenceClassification(c)
    r=m.load_state_dict(state,assign=True,strict=False)
    assert not r.missing_keys and set(r.unexpected_keys)<={"bert.embeddings.position_ids","bert.embeddings.token_type_ids"}
    e=m.bert.embeddings
    e.register_buffer("position_ids",torch.arange(c.max_position_embeddings).unsqueeze(0),persistent=False)
    e.register_buffer("token_type_ids",torch.zeros((1,c.max_position_embeddings),dtype=torch.long),persistent=False)
    del state;m.eval();tok=BertTokenizer(vocab_file=str(modeldir/"vocab.txt"),do_lower_case=True)
    items=json.loads((out/f"{split}_base.json").read_text());rows=[];lat=[]
    for q in items:
        vals=[]
        if q["hyp"] is not None:
            for j in q["order"][:5]:
                t=time.monotonic()
                x=tok(q["docs"][j],q["hyp"],truncation="only_first",max_length=256,return_tensors="pt")
                with torch.inference_mode():v=m(**x).logits[0].softmax(0)
                assert v.numel()==3 and torch.isfinite(v).all()
                vals.append([j,float(v[2]),float(v[0])]);lat.append(time.monotonic()-t)
        rows.append(dict(id=q["id"],values=vals))
    (out/f"{split}_nli.json").write_text(json.dumps(rows))
    print(json.dumps(dict(split=split,questions=len(items),pairs=len(lat),median_seconds=float(np.median(lat)) if lat else 0,seconds=sum(lat))),flush=True)

def read_features(out,split):
    a=json.loads((out/f"{split}_base.json").read_text());b=json.loads((out/f"{split}_nli.json").read_text());assert len(a)==len(b)
    for q,r in zip(a,b):
        assert q["id"]==r["id"]
        q["nli"]={j:np.array([p,n]) for j,p,n in r["values"]}
        assert set(q["nli"])==(set(q["order"][:5]) if q["hyp"] is not None else set())
    return a

def z(q):
    s=np.array(q["base"]);return (s-s.mean())/max(.01,s.std())

def fit(rows):
    xs=[];offset=[];weights=[]
    for q in rows:
        p=[i for i in q["nli"] if q["gold"][i]];n=[i for i in q["nli"] if not q["gold"][i]]
        if not p or not n:continue
        b=z(q)
        for i in p:
            for j in n:
                xs.append(q["nli"][i]-q["nli"][j]);offset.append(b[i]-b[j]);weights.append(1/(len(p)*len(n)))
    if not xs:return np.zeros(2),0
    x=np.array(xs);b=np.array(offset);w=np.array(weights);w/=w.sum();v=np.zeros(2)
    for _ in range(300):
        error=1/(1+np.exp(-np.clip(b+x@v,-30,30)))-1
        v-=.1*(x.T@(w*error)+.1*v)
    return v,len(xs)

def order(q,w):
    if not q["nli"] or not np.any(w):return q["order"]
    s=z(q);return sorted(q["order"][:5],key=lambda i:-(s[i]+q["nli"][i]@w))+q["order"][5:]

def evalrows(rows,w):
    a=h=c=bad1=bad3=forb=gold_count=0;rr=0.;reg=[];improve=[]
    for q in rows:
        o=order(q,w);b=q["order"];g=q["gold"];f=q["forbidden"]
        if any(g):
            a+=1;h+=int(g[o[0]]);c+=int(sum(g[i] for i in o[:3])==sum(g));gold_count+=sum(g[i] for i in o[:3])
            rr+=next(1/(k+1) for k,i in enumerate(o) if g[i])
            if (g[b[0]] and not g[o[0]]) or not set(i for i in b[:3] if g[i])<=set(o[:3]):reg.append(q["id"])
            if (g[o[0]] and not g[b[0]]) or set(i for i in o[:3] if g[i])>set(i for i in b[:3] if g[i]):improve.append(q["id"])
        if any(f):forb+=1;bad1+=int(f[o[0]]);bad3+=int(any(f[i] for i in o[:3]))
    return dict(questions=len(rows),eligible=sum(bool(q["nli"]) for q in rows),answerable=a,top1=h,complete_top3=c,gold_top3=gold_count,mrr=rr/max(a,1),forbidden_questions=forb,forbidden_top1=bad1,forbidden_top3=bad3,changed=sum(order(q,w)!=q["order"] for q in rows),regressed=reg,improved=improve)

def compare(out):
    tr=read_features(out,"train");dv=read_features(out,"dev")
    w,n=fit(tr);b=np.zeros(2);f=np.array([.5,.5])
    result=dict(train_pairs=n,learned_weights=w.tolist(),train={name:evalrows(tr,v) for name,v in [("R1",b),("fixed",f),("learned",w)]},dev={name:evalrows(dv,v) for name,v in [("R1",b),("fixed",f),("learned",w)]},dev_eligible={name:evalrows([q for q in dv if q["nli"]],v) for name,v in [("R1",b),("fixed",f),("learned",w)]})
    (out/"fusion_report.json").write_text(json.dumps(result,indent=2));print(json.dumps(result))

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--mode",required=True,choices=["baseline","train","dev","compare"]);p.add_argument("--root",required=True);p.add_argument("--out",required=True);p.add_argument("--model",default="/home/ubuntu/synora-research/erlangshen-nli-bc3dfd5");a=p.parse_args();out=Path(a.out);out.mkdir(exist_ok=True)
    if a.mode=="baseline":baseline(Path(a.root),out)
    elif a.mode=="compare":compare(out)
    else:infer(out,a.mode,Path(a.model))

"""Evaluate official unquantized Erlangshen against the frozen NLI cases.
Use standard Hugging Face BERT, file-backed weights and safe torch.load.
Never load arbitrary pickles, enable remote code, or relax the task memory limit.
"""
import argparse, ast, json, resource, statistics, time
from pathlib import Path
import torch
from transformers import BertConfig, BertForSequenceClassification, BertTokenizer

def frozen_cases(path):
    tree=ast.parse(Path(path).read_text())
    base=[n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="CASES" for t in n.targets)]
    patches=[n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Subscript) and isinstance(t.value,ast.Name) and t.value.id=="CASES" for t in n.targets)]
    assert len(base)==1 and len(patches)==1
    cases=ast.literal_eval(base[0].value)
    target=patches[0].targets[0]
    assert ast.literal_eval(target.slice)==14
    cases[14]=ast.literal_eval(patches[0].value)
    assert len(cases)==36
    return cases

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--model",required=True);p.add_argument("--cases",required=True);p.add_argument("--out",required=True)
    a=p.parse_args();root=Path(a.model);cases=frozen_cases(a.cases)
    torch.set_num_threads(1);torch.set_num_interop_threads(1)
    start=time.monotonic()
    cfg=BertConfig.from_json_file(str(root/"config.json"))
    labels={int(k):v.lower() for k,v in cfg.id2label.items()}
    assert labels=={0:"contradiction",1:"neutral",2:"entailment"}
    assert cfg.model_type=="bert" and cfg.num_hidden_layers==12 and cfg.hidden_size==768
    cfg._attn_implementation="eager"
    # Map checkpoint tensors directly, avoiding a second allocated parameter copy.
    state=torch.load(root/"pytorch_model.bin",map_location="cpu",weights_only=True,mmap=True)
    assert isinstance(state,dict) and all(isinstance(k,str) and isinstance(v,torch.Tensor) for k,v in state.items())
    with torch.device("meta"):
        model=BertForSequenceClassification(cfg)
    result=model.load_state_dict(state,assign=True,strict=False)
    allowed={"bert.embeddings.position_ids","bert.embeddings.token_type_ids"}
    assert not result.missing_keys and set(result.unexpected_keys)<=allowed, result
    emb=model.bert.embeddings
    emb.register_buffer("position_ids",torch.arange(cfg.max_position_embeddings).unsqueeze(0),persistent=False)
    emb.register_buffer("token_type_ids",torch.zeros((1,cfg.max_position_embeddings),dtype=torch.long),persistent=False)
    del state
    assert all(v.device.type=="cpu" for v in model.parameters())
    model.eval()
    tok=BertTokenizer(vocab_file=str(root/"vocab.txt"),do_lower_case=True)
    assert tok.vocab_size==cfg.vocab_size
    load=time.monotonic()-start
    rows=[];lat=[]
    with torch.inference_mode():
        for cat,prem,hyp,gold in cases:
            t=time.monotonic()
            x=tok(prem,hyp,truncation=True,max_length=128,return_tensors="pt")
            v=model(**x).logits[0];assert v.shape==(3,) and torch.isfinite(v).all()
            scores=torch.softmax(v,dim=0).tolist();pred=labels[int(v.argmax())]
            lat.append(time.monotonic()-t)
            rows.append(dict(category=cat,premise=prem,hypothesis=hyp,gold=gold,prediction=pred,probabilities={labels[i]:scores[i] for i in labels}))
    cats={c:[sum(r["prediction"]==r["gold"] for r in rows if r["category"]==c),sum(r["category"]==c for r in rows)] for c in sorted({r["category"] for r in rows})}
    report=dict(correct=sum(v[0] for v in cats.values()),total=len(rows),by_category=cats,load_seconds=load,median_seconds=statistics.median(lat),peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,results=rows)
    Path(a.out).write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k!="results"},ensure_ascii=False))
if __name__=="__main__":main()

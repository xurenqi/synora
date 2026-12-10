"""UIE-nano official-weight, CPU extraction diagnostic.
PaddleNLP weight MD5 pinned to upstream source; SHA256 pinned after download.
Allow only NumPy array reconstruction globals from the official data file.
No external model code, no unrestricted pickle, no production data.
"""
import argparse,hashlib,json,pickle,resource,statistics,time
from pathlib import Path
import numpy as np
import torch
from transformers import ErnieConfig,ErnieModel,BertTokenizerFast
from torch import nn

CASES=[
("subject","小林最喜欢吃橘子。","喜欢橘子的人",["小林"]),
("subject","小林的朋友最喜欢吃橘子。","喜欢橘子的人",["小林的朋友"]),
("subject","小陈的姐姐是医生。","医生",["小陈的姐姐"]),
("subject","小周的邻居养了一只狗。","养狗的人",["小周的邻居"]),
("subject","小林喜欢苹果，小陈喜欢橘子。","喜欢橘子的人",["小陈"]),
("subject","小林不喜欢橘子。","喜欢橘子的人",[]),
("relation","小林最爱吃橘子，小陈喜欢苹果。","小林喜欢的水果",["橘子"]),
("relation","小林的朋友喜欢橘子。","小林喜欢的水果",[]),
("relation","小陈买了梨，但最喜欢橘子。","小陈喜欢的水果",["橘子"]),
("relation","小周会弹钢琴，但喜欢听吉他。","小周会演奏的乐器",["钢琴"]),
("relation","小陈会游泳，但没有说喜欢游泳。","小陈喜欢的运动",[]),
("relation","小周的邻居养了狗，小周养了猫。","小周养的宠物",["猫"]),
("time","小陈去年在上海工作，今年搬到了深圳。","时间",["去年","今年"]),
("time","小林以前住北京，现在住广州。","小林目前居住的城市",["广州"]),
("time","小周去年住在杭州。","小周目前居住的城市",[]),
("time","小陈三月搬到上海，五月搬到南京。","时间",["三月","五月"]),
("time","小林以前喜欢橘子，现在更喜欢苹果。","小林现在喜欢的水果",["苹果"]),
("time","小周现在喜欢游泳，以前喜欢跑步。","小周以前喜欢的运动",["跑步"]),
("certainty","小周已经去过南京，计划去上海。","小周已经去过的城市",["南京"]),
("certainty","小林可能喜欢橘子。","小林确定喜欢的水果",[]),
("certainty","小陈确认报名网球赛，正在考虑报名篮球赛。","小陈已报名的比赛",["网球赛"]),
("certainty","小周打算去北京，尚未去过。","小周已经去过的城市",[]),
("certainty","小林确认喜欢苹果。","小林确定喜欢的水果",["苹果"]),
("certainty","小陈想知道自己能否参加比赛。","小陈已经参加的比赛",[]),
]

class ArrayOnly(pickle.Unpickler):
    def find_class(self,m,n):
        allowed={("numpy.core.multiarray","_reconstruct"):np.core.multiarray._reconstruct,
                 ("numpy","ndarray"):np.ndarray,("numpy","dtype"):np.dtype}
        if (m,n) not in allowed:raise ValueError("unsupported checkpoint object")
        return allowed[(m,n)]
    def persistent_load(self,pid):raise ValueError("persistent reference forbidden")

class UIE(nn.Module):
    def __init__(self,cfg):
        super().__init__();self.ernie=ErnieModel(cfg);self.linear_start=nn.Linear(cfg.hidden_size,1);self.linear_end=nn.Linear(cfg.hidden_size,1)
    def forward(self,**x):
        h=self.ernie(**x).last_hidden_state
        return self.linear_start(h).squeeze(-1).sigmoid(),self.linear_end(h).squeeze(-1).sigmoid()

def load(root):
    p=root/"model_state.pdparams"
    assert p.stat().st_size==71659589
    with p.open("rb") as f:h=hashlib.file_digest(f,"sha256").hexdigest()
    assert h=="10b2d2f9f82e6ba22ffb04e7f0d7160a8af8bc592ceda8a59efc99d138358866"
    c=json.loads((root/"config.json").read_text())
    c.setdefault("intermediate_size",4*c["hidden_size"]);c.setdefault("layer_norm_eps",1e-12)
    cfg=ErnieConfig.from_dict(c);cfg._attn_implementation="eager"
    assert cfg.hidden_size==312 and cfg.num_hidden_layers==4
    with p.open("rb") as f:raw=ArrayOnly(f).load()
    assert type(raw) is dict
    raw.pop("StructuredToParameterName@@",None)
    assert all(type(k) is str and type(v) is np.ndarray and v.dtype==np.float32 and v.ndim<=2 for k,v in raw.items())
    with torch.device("meta"):model=UIE(cfg)
    target=model.state_dict();mapped={}
    for k,v in raw.items():
        nk=k.replace(".embeddings.layer_norm.",".embeddings.LayerNorm.")
        nk=nk.replace(".encoder.layers.",".encoder.layer.")
        for a,b in [("self_attn.q_proj","attention.self.query"),("self_attn.k_proj","attention.self.key"),("self_attn.v_proj","attention.self.value"),("self_attn.out_proj","attention.output.dense"),("norm1","attention.output.LayerNorm"),("linear1","intermediate.dense"),("linear2","output.dense"),("norm2","output.LayerNorm")]:
            nk=nk.replace("."+a+".","."+b+".")
        if k.endswith(".weight") and (".encoder." in k and ".norm" not in k or ".pooler." in k or k.startswith(("linear_start.","linear_end."))):v=v.T
        assert nk in target and tuple(v.shape)==tuple(target[nk].shape),(k,nk,v.shape)
        mapped[nk]=torch.from_numpy(v)
    model.load_state_dict(mapped,assign=True,strict=True)
    e=model.ernie.embeddings
    for n,b in list(e.named_buffers(recurse=False)):
        if n=="position_ids":e.register_buffer(n,torch.arange(cfg.max_position_embeddings).unsqueeze(0),persistent=False)
        elif n=="token_type_ids":e.register_buffer(n,torch.zeros((1,cfg.max_position_embeddings),dtype=torch.long),persistent=False)
        elif b.device.type=="meta":raise ValueError("unexpected meta buffer")
    assert all(t.device.type=="cpu" for t in model.parameters())
    model.eval()
    return model,BertTokenizerFast(vocab_file=str(root/"vocab.txt"),do_lower_case=True)

def extract(model,tok,text,prompt):
    e=tok(prompt,text,max_length=128,truncation=True,return_offsets_mapping=True,return_tensors="pt")
    seq=e.sequence_ids();offsets=e.pop("offset_mapping")[0].tolist()
    with torch.inference_mode():a,b=model(**e)
    a=a[0].tolist();b=b[0].tolist()
    starts=[i for i,s in enumerate(seq) if s==1 and a[i]>.5 and offsets[i][1]>offsets[i][0]]
    ends=[i for i,s in enumerate(seq) if s==1 and b[i]>.5 and offsets[i][1]>offsets[i][0]]
    # Pair nearest legal start/end, as in UIE span extraction.
    pairs={};i=j=0
    while i<len(starts) and j<len(ends):
        s,z=starts[i],ends[j]
        if s<=z:
            pairs[z]=s;i+=1
            if s==z:j+=1
        else:j+=1
    return [dict(text=text[offsets[s][0]:offsets[z][1]],start=offsets[s][0],end=offsets[z][1],probability=a[s]*b[z]) for z,s in sorted(pairs.items())]

def main():
    p=argparse.ArgumentParser();p.add_argument("--model",required=True);p.add_argument("--out",required=True);a=p.parse_args()
    torch.set_num_threads(1);torch.set_num_interop_threads(1);t=time.monotonic();model,tok=load(Path(a.model));load_s=time.monotonic()-t
    rows=[];lat=[]
    for cat,text,prompt,gold in CASES:
        t=time.monotonic();spans=extract(model,tok,text,prompt);lat.append(time.monotonic()-t)
        pred=[s["text"] for s in spans];rows.append(dict(category=cat,text=text,prompt=prompt,gold=gold,prediction=pred,spans=spans,correct=sorted(pred)==sorted(gold)))
    cats={c:[sum(r["correct"] for r in rows if r["category"]==c),sum(r["category"]==c for r in rows)] for c in sorted({r["category"] for r in rows})}
    report=dict(correct=sum(x[0] for x in cats.values()),total=len(rows),by_category=cats,load_seconds=load_s,median_seconds=statistics.median(lat),peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,results=rows)
    Path(a.out).write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps({k:v for k,v in report.items() if k!="results"},ensure_ascii=False))
if __name__=="__main__":main()

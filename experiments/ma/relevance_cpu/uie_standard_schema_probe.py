"""Independent standard-schema sanity check for UIE-nano.
Uses the frozen probe's verified loader, no changed thresholds or weights.
The broad schema items are manual synthetic examples, not retrieval evaluation.
"""
import argparse,json,time,statistics,resource
from pathlib import Path
import torch
from uie_nano_probe import load,extract

CASES=[
("entity","张三在北京工作。","人名",["张三"]),
("entity","李四从广州搬到了上海。","地名",["广州","上海"]),
("entity","王五于2025年3月加入公司。","时间",["2025年3月"]),
("entity","北京市海淀区人民法院民事判决书。","法院",["北京市海淀区人民法院"]),
("entity","小林的朋友喜欢橘子。","人物",["小林","朋友"]),
("entity","这是一袋橘子。","人名",[]),
("relation","张三的妻子是李四。","张三的妻子",["李四"]),
("relation","王五的职业是电工。","王五的职业",["电工"]),
("relation","赵六喜欢吃橘子。","赵六的爱好",["吃橘子"]),
("relation","小林的朋友叫小陈。","小林的朋友",["小陈"]),
("relation","李四是张三的医生。","张三的医生",["李四"]),
("relation","王五在深圳工作。","王五的妻子",[]),
]
def main():
 p=argparse.ArgumentParser();p.add_argument("--model",required=True);p.add_argument("--out",required=True);a=p.parse_args()
 torch.set_num_threads(1);torch.set_num_interop_threads(1);model,tok=load(Path(a.model))
 rows=[];lat=[]
 for cat,t,q,g in CASES:
  start=time.monotonic();spans=extract(model,tok,t,q);lat.append(time.monotonic()-start)
  v=[x["text"] for x in spans];rows.append(dict(category=cat,text=t,prompt=q,gold=g,prediction=v,exact=sorted(g)==sorted(v)))
 result=dict(correct=sum(x["exact"] for x in rows),total=len(rows),by_category={c:[sum(r["exact"] for r in rows if r["category"]==c),sum(r["category"]==c for r in rows)] for c in ["entity","relation"]},median_seconds=statistics.median(lat),results=rows)
 Path(a.out).write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False))
if __name__=="__main__":main()

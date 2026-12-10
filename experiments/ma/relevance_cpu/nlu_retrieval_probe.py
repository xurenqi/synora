"""Synthetic retrieval diagnostic with shared query and hard negatives.
Existing local BGE/R1/cross encoder only; no new model, no user data.
"""
import argparse,json,time,resource
from pathlib import Path
import numpy as np

# First candidate is gold, others are close negatives; fixed rotation avoids position bias.
CASES=[
("subject","小林喜欢什么水果？",["小林最喜欢吃橘子。","小林的朋友最喜欢吃苹果。","小陈喜欢吃橘子。"]),
("subject","小陈平时喝什么茶？",["小陈常喝茉莉花茶。","小陈的姐姐常喝红茶。","小林常喝茉莉花茶。"]),
("subject","小周养了什么宠物？",["小周养了一只橘猫。","小周的邻居养了一只狗。","小李养了一只橘猫。"]),
("relation","小林喜欢什么运动？",["小林特别喜欢打羽毛球。","小林买过篮球。","小林会游泳，但没说喜欢游泳。"]),
("relation","小陈最常买什么水果？",["小陈经常买梨。","小陈特别喜欢橘子，但很少买。","小陈昨天第一次买苹果。"]),
("relation","小周会演奏什么乐器？",["小周会弹钢琴。","小周喜欢听吉他，但不会弹。","小周买了一把小提琴，但还不会拉。"]),
("negation","小林喜欢吃什么水果？",["小林喜欢吃苹果。","小林不喜欢吃橘子。","小林并不爱吃梨。"]),
("negation","小陈喜欢喝什么？",["小陈爱喝绿茶。","小陈不爱喝咖啡。","小陈从来不喝奶茶。"]),
("negation","小周会什么运动？",["小周会打网球。","小周不会打篮球。","小周不会游泳。"]),
("time","小林现在住在哪里？",["小林现在住广州。","小林去年住北京，已经搬走。","小林以前住上海。"]),
("time","小陈现在喜欢什么水果？",["小陈现在更喜欢苹果。","小陈以前喜欢橘子，现在不喜欢了。","小陈小时候喜欢梨。"]),
("time","小周以前做什么工作？",["小周以前是电工。","小周现在是工程师。","小周明年计划做教师。"]),
("category","小林喜欢什么水果？",["小林爱吃蜜柚。","小林爱吃米饭。","小林爱喝牛奶。"]),
("category","小陈喜欢什么动物？",["小陈特别喜欢水豚。","小陈喜欢樱花。","小陈喜欢自行车。"]),
("category","小周会什么乐器？",["小周会吹长笛。","小周会踢足球。","小周会做饭。"]),
("certainty","小林确认喜欢什么水果？",["小林明确说喜欢梨。","小林可能喜欢苹果。","有人猜测小林喜欢橘子。"]),
("certainty","小陈已经报名了什么比赛？",["小陈确认报名了网球赛。","小陈想报名篮球赛但尚未提交。","小陈在考虑报名游泳赛。"]),
("certainty","小周已经去过哪里？",["小周确认去过南京。","小周打算去北京。","小周可能去上海。"]),
]
def main():
 p=argparse.ArgumentParser();p.add_argument("--mode",choices=["baseline","cross"],required=True);p.add_argument("--out",required=True);p.add_argument("--bge",default="/opt/synora-ma-bge-35bd35a");p.add_argument("--cross",default="/home/ubuntu/synora-research/bge-cross-cbd4c47");a=p.parse_args()
 t=time.monotonic();results={};lat=[]
 if a.mode=="baseline":
  from rebuild.ma_runtime.encoder import BGESmallZhEmbedder
  from rebuild.ma_runtime.retrieval import signals
  from rebuild.ma_runtime.ranker import rank,PARAMETERS
  enc=BGESmallZhEmbedder(a.bge);params=json.loads(PARAMETERS.read_text())
 else:
  import onnxruntime as ort
  from tokenizers import Tokenizer
  opts=ort.SessionOptions();opts.intra_op_num_threads=1;opts.inter_op_num_threads=1;opts.graph_optimization_level=ort.GraphOptimizationLevel.ORT_DISABLE_ALL;opts.enable_cpu_mem_arena=False;opts.enable_mem_pattern=False;opts.add_session_config_entry("session.disable_prepacking","1")
  root=Path(a.cross);s=ort.InferenceSession(str(root/"model.onnx"),sess_options=opts,providers=["CPUExecutionProvider"]);tok=Tokenizer.from_file(str(root/"tokenizer.json"));tok.enable_truncation(max_length=128);tok.enable_padding(pad_id=1,pad_token="<pad>")
 for i,(cat,q,orig) in enumerate(CASES):
  start=time.monotonic();rot=i%3;docs=orig[rot:]+orig[:rot];gold=docs.index(orig[0])
  if a.mode=="baseline":
   cos=enc.encode(docs)@enc.encode([q],is_query=True)[0]
   rows=[dict(id=str(j),text=d,parent="",day=1.) for j,d in enumerate(docs)]
   case=signals(rows,[dict(qid=str(i),q=q,day=2.,visible=[])],enc,top_k=len(rows))[0]
   orders={"BGE":np.argsort(-cos,kind="stable").tolist(),"R1":[int(c["id"]) for c in rank(case,params)]}
  else:
   es=tok.encode_batch([(q,d) for d in docs]);feeds={n.name:np.asarray([getattr(e,{"input_ids":"ids","attention_mask":"attention_mask","token_type_ids":"type_ids"}[n.name]) for e in es],dtype=np.int64) for n in s.get_inputs()}
   v=s.run(None,feeds)[0].reshape(-1);assert len(v)==3 and np.isfinite(v).all()
   orders={"cross":np.argsort(-v,kind="stable").tolist()}
  for name,order in orders.items():
   assert sorted(order)==[0,1,2]
   results.setdefault(name,[]).append(dict(category=cat,query=q,docs=docs,gold=gold,order=order,correct=order[0]==gold))
  lat.append(time.monotonic()-start)
 def summarize(rs):
  return {"top1":sum(r["correct"] for r in rs),"total":len(rs),"by_category":{k:[sum(r["correct"] for r in rs if r["category"]==k),sum(r["category"]==k for r in rs)] for k in sorted({r["category"] for r in rs})}}
 report=dict(metrics={k:summarize(v) for k,v in results.items()},seconds=time.monotonic()-t,median_query_seconds=float(np.median(lat)),peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,results=results)
 Path(a.out).write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps({k:v for k,v in report.items() if k!="results"},ensure_ascii=False))
if __name__=="__main__":main()

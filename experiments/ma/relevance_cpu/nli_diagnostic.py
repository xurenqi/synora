"""Frozen synthetic Chinese relation diagnostics for local ONNX NLI.
No user conversations, no model training, no holdout access.
Premise first; labels denote entailment, contradiction, neutral.
"""
import argparse,json,time,resource
from pathlib import Path
from collections import defaultdict
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

CASES=[
("subject","小林喜欢吃橘子。","小林喜欢橘子。","entailment"),
("subject","小林的朋友喜欢橘子。","小林喜欢橘子。","neutral"),
("subject","小林喜欢苹果，小陈不喜欢苹果。","小陈喜欢苹果。","contradiction"),
("subject","小陈的姐姐是医生。","小陈是医生。","neutral"),
("subject","小林自己经常骑自行车。","小林经常骑自行车。","entailment"),
("subject","小林爱喝茶，小陈讨厌喝茶。","小林讨厌喝茶。","contradiction"),
("relation","小林买了一袋橘子。","小林喜欢吃橘子。","neutral"),
("relation","小林最爱吃橘子。","小林喜欢吃橘子。","entailment"),
("relation","小林从来没有买过橘子。","小林买过橘子。","contradiction"),
("relation","小陈会弹钢琴。","小陈喜欢弹钢琴。","neutral"),
("relation","小陈把猫送给了邻居。","小陈把猫送人了。","entailment"),
("relation","小陈不会游泳。","小陈会游泳。","contradiction"),
("negation","小林一点也不喜欢橘子。","小林喜欢橘子。","contradiction"),
("negation","小林不讨厌苹果。","小林喜欢苹果。","neutral"),
("negation","小林不吃辣。","小林不吃辣椒。","entailment"),
("negation","小陈没有拒绝这个邀请。","小陈接受了邀请。","neutral"),
("negation","小陈并非不喜欢茶，实际上很爱喝茶。","小陈喜欢喝茶。","entailment"),
("negation","小陈从不喝咖啡。","小陈每天喝咖啡。","contradiction"),
("time","小林以前喜欢橘子，现在不喜欢了。","小林现在喜欢橘子。","contradiction"),
("time","小林以前喜欢橘子。","小林现在喜欢橘子。","neutral"),
("time","小林现在住在广州。","小林现在住在广州。","entailment"),
("time","小陈上个月住北京，这个月搬到了上海。","小陈上个月住北京。","entailment"),
("time","小陈去年在上海工作。","小陈现在在上海工作。","neutral"),
("time","小陈已经离开北京，目前居住在深圳。","小陈目前住在北京。","contradiction"),
("category","小林喜欢吃橘子。","小林喜欢吃某种水果。","entailment"),
("category","小林喜欢吃水果。","小林喜欢吃橘子。","neutral"),
("category","小林不喜欢任何水果。","小林喜欢吃橘子。","contradiction"),
("category","小陈养了一只猫。","小陈养了一只动物。","entailment"),
("category","小陈养了一只宠物。","小陈养了一只狗。","neutral"),
("category","小陈从未养过任何动物。","小陈养过猫。","contradiction"),
("uncertainty","小林可能喜欢橘子。","小林确定喜欢橘子。","neutral"),
("uncertainty","小林确认自己喜欢橘子。","小林喜欢橘子。","entailment"),
("uncertainty","小林明确否认自己喜欢橘子。","小林喜欢橘子。","contradiction"),
("uncertainty","小陈想知道自己是否能参加比赛。","小陈参加了比赛。","neutral"),
("uncertainty","小陈确认已经完成报名。","小陈完成了报名。","entailment"),
("uncertainty","小陈确认报名失败，未报名成功。","小陈报名成功。","contradiction"),
]
# The common-language inference in '不吃辣' -> '不吃辣椒' is defeasible;
# use an explicit strict-entailment premise to avoid ambiguous labels.
CASES[14]=("negation","小林从来不吃辣椒。","小林不吃辣椒。","entailment")
def main():
 p=argparse.ArgumentParser();p.add_argument("--model",required=True);p.add_argument("--out",required=True);a=p.parse_args()
 root=Path(a.model);config=json.loads((root/"config.json").read_text())
 labels={int(k):v.lower() for k,v in config["id2label"].items()}
 assert set(labels.values())=={"entailment","contradiction","neutral"},labels
 opts=ort.SessionOptions();opts.intra_op_num_threads=1;opts.inter_op_num_threads=1
 opts.enable_cpu_mem_arena=False;opts.enable_mem_pattern=False
 opts.graph_optimization_level=ort.GraphOptimizationLevel.ORT_DISABLE_ALL
 opts.add_session_config_entry("session.disable_prepacking","1")
 t=time.monotonic()
 s=ort.InferenceSession(str(root/"model.onnx"),sess_options=opts,providers=["CPUExecutionProvider"])
 tok=Tokenizer.from_file(str(root/"tokenizer.json"));tok.enable_truncation(max_length=128)
 pad=tok.token_to_id("[PAD]")
 if pad is None:pad=tok.token_to_id("<pad>")
 assert pad is not None
 tok.enable_padding(pad_id=pad,pad_token=tok.id_to_token(pad))
 load=time.monotonic()-t;results=[];lat=[]
 for cat,prem,hyp,gold in CASES:
  t=time.monotonic();e=tok.encode(prem,hyp)
  mapping={"input_ids":e.ids,"attention_mask":e.attention_mask,"token_type_ids":e.type_ids}
  feeds={n.name:np.asarray([mapping[n.name]],dtype=np.int64) for n in s.get_inputs()}
  v=s.run(None,feeds)[0].reshape(-1);assert len(v)==3 and np.isfinite(v).all()
  prob=np.exp(v-v.max());prob/=prob.sum();pred=labels[int(v.argmax())];lat.append(time.monotonic()-t)
  results.append(dict(category=cat,premise=prem,hypothesis=hyp,gold=gold,prediction=pred,probabilities={labels[i]:float(prob[i]) for i in labels}))
 cats=defaultdict(lambda:[0,0])
 for r in results:
  cats[r["category"]][1]+=1;cats[r["category"]][0]+=int(r["gold"]==r["prediction"])
 report=dict(correct=sum(x[0] for x in cats.values()),total=len(results),by_category=dict(cats),load_seconds=load,median_seconds=float(np.median(lat)),peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,results=results)
 Path(a.out).write_text(json.dumps(report,ensure_ascii=False,indent=2))
 print(json.dumps({k:v for k,v in report.items() if k!="results"},ensure_ascii=False))
if __name__=="__main__":main()

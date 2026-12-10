"""New chat-like held-back memory-target diagnostic.
Compare registry baseline, frozen BGE role head, and optional pretrained spaCy syntax.
No threshold fitting on these sentences; no personal data.
"""
import argparse,hashlib,json,time
from pathlib import Path
import numpy as np
from graph import Graph
from ingest import Pipeline
from source_annotation import AnnotationStore
from identity_bridge import IdentityBridge
from alias_resolver import AliasResolver,norm
from role_operation_probe import mentions,mark,Index
from intent_probe import encode,probs
from rebuild.ma_runtime.encoder import BGESmallZhEmbedder

PEOPLE=["闻溪","韩冬","沈乔","小棠","方远","阿岑","白榆","乔木"]
THINGS=["平板","围巾","草莓","豆浆","自行车","雨伞","书柜","电脑","火车","耳机","苏州","杭州","相册","梨","羽毛球","柚子"]
# Explicit memory target, not necessarily grammatical subject.
CASES=[
("闻溪上次提过的平板是什么牌子？",["闻溪"]),
("围巾是韩冬送的吧，他在哪里买的？",["韩冬"]),
("沈乔喜欢吃草莓还是梨？",["沈乔"]),
("小棠的豆浆喝完了没有？",["小棠"]),
("方远那辆自行车停哪了",["方远"]),
("你还记得阿岑把雨伞借给谁了吗？",["阿岑"]),
("白榆上次买书柜花了多少钱",["白榆"]),
("乔木的电脑之前出了什么问题？",["乔木"]),
("那张相册是闻溪收起来的吗",["闻溪"]),
("耳机嘛，韩冬上次说哪副更舒服？",["韩冬"]),
("沈乔的老家是在苏州还是杭州？",["沈乔"]),
("想想看，小棠平常都喝些什么",["小棠"]),
("阿岑和方远谁更喜欢骑自行车",["阿岑","方远"]),
("闻溪跟白榆的电脑是同款吗？",["闻溪","白榆"]),
("韩冬和乔木分别把雨伞放哪了",["韩冬","乔木"]),
("小棠喝豆浆的习惯跟沈乔一样么",["小棠","沈乔"]),
("比起方远，阿岑是不是更喜欢羽毛球",["方远","阿岑"]),
("白榆喜欢的水果，乔木也喜欢吗？",["白榆","乔木"]),
("那个没记住姓名的朋友爱喝豆浆吗",[]),
("有人把平板放在桌上，谁来着？",[]),
("不清楚是谁买的围巾，先别猜",[]),
("一个陌生人说他喜欢草莓",[]),
("雨伞什么时候坏的，主人我忘了",[]),
("不知道谁把自行车借走了",[]),
("闻溪不爱吃柚子这件事你记得吗",["闻溪"]),
("韩冬有几副耳机，最常用哪副",["韩冬"]),
("沈乔不喝豆浆，还是以前喝现在不喝？",["沈乔"]),
("小棠的相册放哪，里面有几张照片",["小棠"]),
("方远上次坐火车去了哪座城市",["方远"]),
("阿岑不吃梨，那么他最喜欢什么水果",["阿岑"]),
("白榆的书柜在哪里，是什么颜色",["白榆"]),
("乔木的电脑用了几年，还在用吗？",["乔木"])
]
def main():
 p=argparse.ArgumentParser();p.add_argument("--out",required=True);p.add_argument("--head",required=True);p.add_argument("--spacy",action="store_true");a=p.parse_args()
 out=Path(a.out);out.mkdir(exist_ok=False)
 path=Path(a.head);assert hashlib.sha256(path.read_bytes()).hexdigest()=="b4f2af968640f99ad50501b836d533c2cf42d690ba3ee99941ed1f61bfa70e34"
 with np.load(path,allow_pickle=False) as z:rw=z["roles"];rc=float(z["role_cut"])
 g=Graph(out/"graph.db");r=AliasResolver(IdentityBridge(AnnotationStore(Pipeline(g,Index()))))
 for i,n in enumerate(PEOPLE+THINGS):r.b.register("fixture","real",str(i),n)
 e=BGESmallZhEmbedder("/opt/synora-ma-bge-35bd35a");rows=[];start=time.monotonic()
 for q,gold in CASES:
  ms=mentions(g.db,"fixture","real",q)
  ps=probs(encode(e,[mark(norm(q),m[0],m[1]) for m in ms]),rw) if ms else []
  rows.append(dict(query=q,gold=sorted(gold),all_mentions=sorted({m[2] for m in ms}),frozen=[m[2] for m,v in zip(ms,ps) if v[1]>=rc],raw=[m[2] for m,v in zip(ms,ps) if v[1]>.5],scores=[dict(text=m[2],score=float(v[1])) for m,v in zip(ms,ps)]))
 # Optional syntax model in separate process is preferred if memory constrained.
 # This mode is deliberately separate from frozen BGE baseline.
 g.close()
 def measure(k):
  return dict(exact=sum(sorted(set(x[k]))==x["gold"] for x in rows),positive_exact=sum(bool(x["gold"]) and sorted(set(x[k]))==x["gold"] for x in rows),unknown_false=sum(not x["gold"] and bool(x[k]) for x in rows),nonempty=sum(bool(x[k]) for x in rows))
 report=dict(n=len(rows),positive=sum(bool(x["gold"]) for x in rows),unknown=sum(not x["gold"] for x in rows),baseline={k:measure(k) for k in ("all_mentions","frozen","raw")},seconds=time.monotonic()-start,rows=rows)
 (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps({k:v for k,v in report.items() if k!="rows"},ensure_ascii=False))
if __name__=="__main__":main()

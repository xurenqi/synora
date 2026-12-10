"""Read-only query target candidate ranking, no automatic identity commitment.
Frozen token-span BGE head; explicit contrast cues are soft features only.
Every test question below is newly authored; no fitting or cutoff adjustment.
"""
import argparse,hashlib,json,re,time
from pathlib import Path
import numpy as np
from tokenizers import Tokenizer
from rebuild.ma_runtime.encoder import BGESmallZhEmbedder
from graph import Graph
from ingest import Pipeline
from source_annotation import AnnotationStore
from identity_bridge import IdentityBridge
from alias_resolver import AliasResolver
from role_operation_probe import mentions,Index
from token_role_probe import features
from intent_probe import probs

# All registered names are supplied by a synthetic registry, not by target labels.
REGISTRY=["许澄","陆野","温雪","程野","梁书","江禾","陈遥","林愿","顾池","孟桐","夏至","方舟",
"橙汁","雨靴","吉他","咖喱","蓝牙耳机","保温杯","红茶","羽毛球","旧相册","电动车","键盘","猫粮",
"松林公寓","南门","西门","江岸花园","青岛","厦门","云岭书店","木桥咖啡","南区","北区",
"天河科技","北湖公司","空气净化器","电热毯","笔记本","投影机"]
# Memory targets (not universal grammatical subjects). Cases with unknown
# targets are separately scored; a returned ranking is never a factual binding.
CASES=[
("陆野买的雨靴是什么牌子的",["陆野"],"plain"),
("保温杯呢，温雪上次提过哪个牌子",["温雪"],"inverted"),
("许澄说梁书爱喝橙汁，梁书还喝什么",["梁书"],"reported"),
("咖喱是江禾送的，陈遥为什么不吃",["陈遥"],"reported"),
("顾池把蓝牙耳机放哪了",["顾池"],"plain"),
("林愿和孟桐谁更喜欢羽毛球",["林愿","孟桐"],"comparison"),
("陆野跟程野的吉他是一款吗",["陆野","程野"],"comparison"),
("松林公寓在南门还是西门附近",["松林公寓"],"alternatives"),
("江岸花园是在青岛还是厦门",["江岸花园"],"alternatives"),
("许澄喜欢的是红茶还是橙汁",["许澄"],"alternatives"),
("温雪买的不是键盘，是蓝牙耳机，温雪何时买的",["温雪"],"correction"),
("旧相册不是陆野的，是林愿的，林愿哪年拍的",["林愿"],"correction"),
("不是顾池，是陈遥买的保温杯，陈遥买了几个",["陈遥"],"correction"),
("我说的不是程野而是夏至，夏至在哪工作",["夏至"],"correction"),
("问的是孟桐，不是梁书，孟桐最喜欢哪种红茶",["孟桐"],"correction"),
("不是电动车坏了，是空气净化器，空气净化器哪里坏了",["空气净化器"],"correction"),
("木桥咖啡在南区还是北区",["木桥咖啡"],"alternatives"),
("云岭书店和木桥咖啡离得远不远",["云岭书店","木桥咖啡"],"comparison"),
("青岛与厦门哪边更暖和",["青岛","厦门"],"comparison"),
("天河科技做的投影机支持什么接口",["天河科技"],"plain"),
("笔记本用了几年了",["笔记本"],"object"),
("空气净化器的滤芯是什么型号",["空气净化器"],"object"),
("电热毯和保温杯哪一个更费电",["电热毯","保温杯"],"comparison"),
("谁把键盘借走了，我忘了",[],"unknown"),
("有个没记住名字的人说不吃猫粮",[],"unknown"),
("不知道谁买了投影机，别算在方舟头上",[],"unknown"),
("没说过姓名的那位喜欢红茶还是橙汁",[],"unknown"),
("是谁把雨靴留在北区",[],"unknown"),
("陆野不是不喜欢红茶吗",["陆野"],"negation"),
("温雪不喜欢橙汁还是不喜欢咖喱",["温雪"],"negation"),
("许澄说顾池和孟桐都爱打羽毛球，两人谁更常去",["顾池","孟桐"],"reported"),
("北湖公司跟天河科技相比规模如何",["北湖公司","天河科技"],"comparison"),
("方舟的笔记本在哪，是什么型号",["方舟"],"mixed"),
("江禾有几个保温杯，分别放哪",["江禾"],"mixed"),
("顾池那辆电动车不是坏了吗，修好没有",["顾池"],"negation"),
("别弄混了，问的是江岸花园，不是松林公寓",["江岸花园"],"correction")
]
def cue(query,cands):
 # Generic explicit contrast syntax only. Match registered names exactly.
 # Never suppress on bare negation; require an explicit replacement structure.
 # A soft penalty is deliberately fixed, not selected on evaluation labels.
 out={c:[] for c in cands}
 for c in cands:
  a=re.escape(c)
  if re.search("不是"+a+"(?:的)?[，,、 ]*(?:是|而是)",query) or re.search("问的是[^，,。]+[，, ]*不是"+a,query):
   out[c].append("explicit_rejected_alternative")
  if re.search("不是[^，,。]+[，, ]*(?:是|而是)"+a,query) or re.search("问的是"+a,query):
   out[c].append("explicit_replacement")
 # In a location-alternative question, mentioned locations after the explicit
 # location predicate are candidate values, not necessarily query targets.
 m=re.search("位于|坐落于|在",query)
 if m and "还是" in query[m.end():]:
  tail=query[m.end():];left,right=tail.split("还是",1)
  if any(query.find(c)<m.start() for c in cands):
   for c in cands:
    if c in left or c in right:out[c].append("location_value_option")
 return out

def metrics(rows,k):
 pos=[r for r in rows if r["gold"]];unk=[r for r in rows if not r["gold"]]
 def recall(n):
  return sum(len(set(r[k][:n])&set(r["gold"])) for r in pos)/sum(len(r["gold"]) for r in pos)
 return dict(top1_hit=sum(bool(set(r[k][:1])&set(r["gold"])) for r in pos),complete2=sum(set(r["gold"])<=set(r[k][:2]) for r in pos),complete3=sum(set(r["gold"])<=set(r[k][:3]) for r in pos),recall1=recall(1),recall2=recall(2),recall3=recall(3),unknown_top1_nonempty=sum(bool(r[k][:1]) for r in unk))
def main():
 p=argparse.ArgumentParser();p.add_argument("--out",required=True);p.add_argument("--head",required=True);a=p.parse_args();out=Path(a.out);out.mkdir(exist_ok=False)
 path=Path(a.head);assert hashlib.sha256(path.read_bytes()).hexdigest()=="19bd01e79889b18ed8456ec41c46088143d22398e896c8d53382b8199cfdf5cb"
 with np.load(path,allow_pickle=False) as z:w=z["span"];cut=float(z["span_cut"])
 g=Graph(out/"graph.db");r=AliasResolver(IdentityBridge(AnnotationStore(Pipeline(g,Index()))))
 for i,n in enumerate(REGISTRY):r.b.register("fixture","real",str(i),n)
 cases=[]
 for q,gold,kind in CASES:
  ms=mentions(g.db,"fixture","real",q);cs=list(dict.fromkeys(m[2] for m in ms));cases.append((q,cs,gold))
 e=BGESmallZhEmbedder("/opt/synora-ma-bge-35bd35a");root=Path("/opt/synora-ma-bge-35bd35a")
 matches=[p for p in root.glob("**/*.json") if p.stat().st_size<10_000_000 and hashlib.sha256(p.read_bytes()).hexdigest()=="48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26"]
 assert len(matches)==1;tok=Tokenizer.from_file(str(matches[0]));start=time.monotonic()
 xx,xy,groups=features(e,tok,cases);p=probs(xx[1],w);rows=[]
 for (q,cs,gold,ix),(_,_,kind) in zip(groups,CASES):
  s={c:float(p[i,1]) for c,i in zip(cs,ix)};h=cue(q,cs)
  def adjusted(c):
   return s[c]+.25*("explicit_replacement" in h[c])-.25*("explicit_rejected_alternative" in h[c])-.25*("location_value_option" in h[c])
  base=sorted(cs,key=lambda c:-s[c]);guard=sorted(cs,key=lambda c:-adjusted(c))
  rows.append(dict(query=q,gold=gold,kind=kind,registry=cs,span=base,context_rank=guard,scores=s,cues=h,old_accept=[c for c in cs if s[c]>=cut],identity_committed=False))
 # Candidate rank only: no threshold adjustment, all mentions preserved.
 report=dict(n=len(rows),positive=sum(bool(r["gold"]) for r in rows),unknown=sum(not r["gold"] for r in rows),span_cut=cut,rank_metrics={k:metrics(rows,k) for k in ("registry","span","context_rank")},cue_rows=sum(any(r["cues"].values()) for r in rows),changed_top1=sum(r["span"][:1]!=r["context_rank"][:1] for r in rows),old_accept_exact=sum(set(r["old_accept"])==set(r["gold"]) for r in rows),old_wrong_accept=sum(bool(set(r["old_accept"])-set(r["gold"])) for r in rows),committed=0,seconds=time.monotonic()-start,rows=rows)
 (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
 print(json.dumps({k:v for k,v in report.items() if k!="rows"},ensure_ascii=False))
 for r in rows:
  if r["span"][:1]!=r["context_rank"][:1]:print(json.dumps({k:r[k] for k in ("query","gold","span","context_rank","cues")},ensure_ascii=False))
 g.close()
if __name__=="__main__":main()

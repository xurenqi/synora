"""Frozen token-state vs pooled-state mention role diagnostic.
All sentences original, distinct splits; candidate lists emulate registered aliases.
Memory target labels are not universal grammatical subjects.
"""
import argparse,hashlib,json,time
from pathlib import Path
import numpy as np
from tokenizers import Tokenizer
from rebuild.ma_runtime.encoder import BGESmallZhEmbedder
from role_operation_probe import head,pick_cut
from intent_probe import probs
# sentence, candidate entities known to the registry, memory targets
TRAIN=[
("云杉把水杯放哪了",["云杉","水杯"],["云杉"]),
("雨衣是林川买的，他花了多少",["雨衣","林川"],["林川"]),
("陈朔说许竹不喝奶茶，许竹平时喝啥",["陈朔","许竹","奶茶"],["许竹"]),
("秦川和苏柚谁更喜欢滑雪",["秦川","苏柚","滑雪"],["秦川","苏柚"]),
("哪位客人拿走了蓝伞",["蓝伞"],[]),
("那台路由器支持哪种协议",["路由器"],["路由器"]),
("我想知道南湖在哪个区",["南湖"],["南湖"]),
("阿暮的旅行箱有几个",["阿暮","旅行箱"],["阿暮"]),
("咖啡是孟离不喝的饮品吗",["咖啡","孟离"],["孟离"]),
("小原听说乔森爱吃饼干，乔森还爱吃什么",["小原","乔森","饼干"],["乔森"]),
("宋宁和沈岸的耳机是不是同款",["宋宁","沈岸","耳机"],["宋宁","沈岸"]),
("不知道谁送来的台灯",["台灯"],[]),
("北辰公司主营什么",["北辰公司"],["北辰公司"]),
("冰箱的型号是什么",["冰箱"],["冰箱"]),
("图书馆是坐落在东城的吗",["图书馆","东城"],["图书馆"]),
("梁星的同事是谁，名字忘了",["梁星"],["梁星"]),
("黄桃和苹果，江临更喜欢哪个",["黄桃","苹果","江临"],["江临"]),
("韩石不爱吃的水果有哪些",["韩石","水果"],["韩石"]),
("有人说过自行车坏了，可我不记得谁",["自行车"],[]),
("蓝桥到海港有多远",["蓝桥","海港"],["蓝桥","海港"]),
("吴浅转述周末郊游的事，杜叶那天去了哪里",["吴浅","郊游","杜叶"],["杜叶"]),
("雪松的相机借给白简了，雪松什么时候买的相机",["雪松","相机","白简"],["雪松"]),
("那个不认识的人有几本画册",["画册"],[]),
("桃木桌是哪个品牌的",["桃木桌"],["桃木桌"])
]
DEV=[
("明瑶那双靴子是哪天买的",["明瑶","靴子"],["明瑶"]),
("陆新说秋槿养了猫，秋槿给猫起了啥名",["陆新","秋槿","猫"],["秋槿"]),
("电风扇功率多大",["电风扇"],["电风扇"]),
("是谁把钥匙塞进书架了",["钥匙","书架"],[]),
("罗山与夏芽对花茶的偏好相同吗",["罗山","夏芽","花茶"],["罗山","夏芽"]),
("贝果呢，柏云有没有说不吃",["贝果","柏云"],["柏云"]),
("之前有个人提过吉他，名字不清楚",["吉他"],[]),
("星河科技主要做哪类产品",["星河科技","产品"],["星河科技"]),
("秦月从安远那里借的书是什么题材",["秦月","安远","书"],["秦月"]),
("陶瓷杯跟玻璃杯哪个耐热",["陶瓷杯","玻璃杯"],["陶瓷杯","玻璃杯"]),
("青栎公园在西街吗",["青栎公园","西街"],["青栎公园"]),
("不知是哪位同学喜欢西瓜",["西瓜"],[])
]
TEST=[
("方柯上次买的音响，后来退了吗",["方柯","音响"],["方柯"]),
("围棋是许灯的爱好吧？",["围棋","许灯"],["许灯"]),
("谭墨跟我提到顾南，顾南最喜欢吃啥",["谭墨","顾南"],["顾南"]),
("安竹把羽绒服落在苏城的哪家店了",["安竹","羽绒服","苏城"],["安竹"]),
("那个没说过姓名的人收藏了几枚邮票",["邮票"],[]),
("谁把电饭煲搬到厨房的，先别猜",["电饭煲","厨房"],[]),
("银河投影仪支持4K吗",["银河投影仪"],["银河投影仪"]),
("棉麻衣服能不能用洗衣机洗",["棉麻衣服","洗衣机"],["棉麻衣服"]),
("白屿民宿离车站有多远",["白屿民宿","车站"],["白屿民宿","车站"]),
("梅舟的猫粮是不是买错口味了",["梅舟","猫粮"],["梅舟"]),
("叶时和秋海谁买的唱片更多",["叶时","秋海","唱片"],["叶时","秋海"]),
("相机是石禾送给季明的，季明用的是什么镜头",["相机","石禾","季明","镜头"],["季明"]),
("不记得是谁说自己讨厌香菜了",["香菜"],[]),
("洛桥和西湾的气温差多少",["洛桥","西湾"],["洛桥","西湾"]),
("平板不是柯宁的，是夏遥的，夏遥哪年买的",["平板","柯宁","夏遥"],["夏遥"]),
("清音公司上个月做了什么项目",["清音公司"],["清音公司"]),
("果汁嘛，江照之前说喜欢哪种",["果汁","江照"],["江照"]),
("陈汐的自行车跟傅宁的一样重吗",["陈汐","自行车","傅宁"],["陈汐","傅宁"]),
("也不知道哪个邻居借走了梯子",["梯子"],[]),
("说起来，奶茶是贺云请的，郁兰为什么没喝",["奶茶","贺云","郁兰"],["郁兰"]),
("南星大厦位于东港还是北港",["南星大厦","东港","北港"],["南星大厦"]),
("邵清的电脑坏了几次，还在用吗",["邵清","电脑"],["邵清"]),
("不清楚是谁买了蛋糕，别算到周微名下",["蛋糕","周微"],[]),
("楚禾与宋墨喜欢的甜品分别是哪类",["楚禾","宋墨","甜品"],["楚禾","宋墨"])
]
def unit(v):
 return v/max(float(np.linalg.norm(v)),1e-9)
def features(e,tok,cases):
 xs=[[],[],[]];y=[];groups=[]
 for q,cands,gold in cases:
  enc=tok.encode(q);assert len(enc.ids)<=256
  feed={k:np.array([v],dtype=np.int64) for k,v in [("input_ids",enc.ids),("attention_mask",enc.attention_mask),("token_type_ids",enc.type_ids)]}
  h=e.session.run(None,feed)[0][0];assert h.ndim==2 and len(h)==len(enc.ids)
  ids=[]
  for c in cands:
   # All occurrences pooled; never use expected roles to choose a mention.
   starts=[];p=q.find(c)
   while p>=0:
    starts.append((p,p+len(c)));p=q.find(c,p+1)
   ix=[i for i,(a,b) in enumerate(enc.offsets) if a<b and any(a<z and p<b for p,z in starts)]
   assert ix,(q,c,enc.offsets)
   # Marked CLS baseline from identical candidate list, same supervised splits.
   p,z=starts[0];marked=q[:p]+"【候选】"+q[p:z]+"【结束】"+q[z:]
   cls=e.encode([marked])[0];span=unit(h[ix].mean(0))
   neigh=sorted({j for i in ix for j in range(max(0,i-2),min(len(h),i+3)) if j not in ix and enc.offsets[j][0]<enc.offsets[j][1]})
   context=unit(h[neigh].mean(0)) if neigh else np.zeros_like(span)
   xs[0].append(cls);xs[1].append(span);xs[2].append(np.r_[span,context]/np.sqrt(2))
   ids.append(len(y));y.append(int(c in gold))
  groups.append((q,cands,gold,ids))
 return [np.array(x) for x in xs],np.array(y),groups
def evaluate(p,groups,cut):
 rows=[]
 for q,cs,g,ix in groups:
  raw=[c for c,i in zip(cs,ix) if p[i,1]>.5]
  accept=[c for c,i in zip(cs,ix) if p[i,1]>=cut and p[i,1]>.5]
  rows.append(dict(q=q,gold=g,raw=raw,accepted=accept,scores={c:float(p[i,1]) for c,i in zip(cs,ix)}))
 def m(k):
  return dict(exact=sum(set(x[k])==set(x["gold"]) for x in rows),positive_exact=sum(bool(x["gold"]) and set(x[k])==set(x["gold"]) for x in rows),wrong_accept=sum(bool(set(x[k])-set(x["gold"])) for x in rows),nonempty=sum(bool(x[k]) for x in rows),unknown_false=sum(not x["gold"] and bool(x[k]) for x in rows),candidate_correct=sum(len(set(x[k])&set(x["gold"])) for x in rows),candidate_total=sum(len(x[k]) for x in rows))
 return dict(raw=m("raw"),accepted=m("accepted"),rows=rows)
def main():
 p=argparse.ArgumentParser();p.add_argument("--out",required=True);a=p.parse_args();out=Path(a.out);out.mkdir(exist_ok=False)
 e=BGESmallZhEmbedder("/opt/synora-ma-bge-35bd35a");root=Path("/opt/synora-ma-bge-35bd35a")
 # Select the exact published tokenizer by hash, not private runtime state.
 matches=[p for p in root.glob("**/*.json") if p.stat().st_size<10_000_000 and hashlib.sha256(p.read_bytes()).hexdigest()=="48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26"]
 assert len(matches)==1;tok=Tokenizer.from_file(str(matches[0]));start=time.monotonic()
 tx,ty,tg=features(e,tok,TRAIN);dx,dy,dg=features(e,tok,DEV);xx,xy,xg=features(e,tok,TEST)
 report=dict(train=len(TRAIN),dev=len(DEV),test=len(TEST),positive=sum(bool(g) for q,c,g in TEST),candidates=len(xy),gold_candidates=int(xy.sum()),models={});arrays={}
 for j,name in enumerate(["marked_cls","span","span_context"]):
  w=head(tx[j],ty,2);dp=probs(dx[j],w)
  # Dev-only precision gate for positive candidates, never fit test labels.
  cut=1.01
  for c in (.5,.55,.6,.65,.7,.75,.8,.85,.9):
   keep=dp[:,1]>=c
   if keep.any() and not np.any(keep&(dy==0)):cut=c;break
  result=evaluate(probs(xx[j],w),xg,cut);result.update(cut=cut,dev_positive_accept=int((dp[:,1]>=cut).sum()))
  report["models"][name]=result;arrays[name]=w;arrays[name+"_cut"]=cut
 report["seconds"]=time.monotonic()-start
 (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2));np.savez(out/"heads.npz",**arrays)
 print(json.dumps({**report,"models":{k:{x:y for x,y in v.items() if x!="rows"} for k,v in report["models"].items()}}))
if __name__=="__main__":main()

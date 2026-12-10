"""Frozen checkpoint retest, original independently phrased chat-like questions.
Single operation and mixed operation are evaluated separately.
Subject means the explicit registered memory target, not grammatical subject.
No fitting, threshold changes, or graph traversal.
"""
import argparse,hashlib,json,time
from collections import defaultdict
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
# New people and objects; no mechanically substituted templates.
PEOPLE=["苏禾","阿杰","孟琪","周航","小夏","老程","林舟","许安"]
OBJECTS=["橙子","吉他","耳机","蓝牙音箱","咖啡","猫粮","书包","自行车","电钻","红茶","漫画","水果","充电器","键盘","广州","苏州","上海","牛奶"]
# (utterance, operation, explicit registered target(s)).
CASES=[
("苏禾之前说她爱吃橙子，这算哪类水果来着？","category",["苏禾"]),
("阿杰那把吉他是民谣的还是电吉他的类型？","category",["阿杰"]),
("孟琪买的那副耳机属于哪一类产品呀","category",["孟琪"]),
("蓝牙音箱是周航买的，它属于哪种设备？","category",["周航"]),
("小夏喜欢喝的咖啡是什么类别的饮品？","category",["小夏"]),
("没告诉你名字的那个人爱吃哪类水果？","category",[]),
("老程把自行车停哪了，记得不","location",["老程"]),
("电钻呢，林舟收在哪个地方了？","location",["林舟"]),
("许安之前那台音箱现在放哪儿","location",["许安"]),
("苏禾是不是把充电器留在广州了，具体在哪？","location",["苏禾"]),
("阿杰最喜欢去的咖啡店在什么地方","location",["阿杰"]),
("有人把书包收起来了，你知道在哪不？","location",[]),
("孟琪手上还有几副耳机啊","count",["孟琪"]),
("周航买蓝牙音箱买了几台来着","count",["周航"]),
("你数数，小夏一共收藏了多少本漫画","count",["小夏"]),
("老程到底有几辆自行车？","count",["老程"]),
("林舟的键盘是不是不止一个，总共有几个？","count",["林舟"]),
("不知道是谁买的，那些充电器一共几件？","count",[]),
("苏禾跟孟琪，哪一个更喜欢喝红茶？","compare",["苏禾","孟琪"]),
("阿杰和周航的音乐口味差不多吗","compare",["阿杰","周航"]),
("许安收藏的漫画比小夏多吗？","compare",["许安","小夏"]),
("老程与林舟的自行车偏好有什么不同","compare",["老程","林舟"]),
("小夏和苏禾喝咖啡的习惯一样不","compare",["小夏","苏禾"]),
("周航跟阿杰谁的耳机更多？","compare",["周航","阿杰"]),
("苏禾明确说过不爱吃哪些水果？","negative",["苏禾"]),
("阿杰有什么乐器是完全不想碰的？","negative",["阿杰"]),
("孟琪最讨厌的耳机品牌是啥","negative",["孟琪"]),
("小夏不喝什么饮料来着","negative",["小夏"]),
("老程说过哪些自行车他不考虑买？","negative",["老程"]),
("某个没记过姓名的朋友不吃哪种猫粮？","negative",[]),
("林舟什么时候买的电钻","other",["林舟"]),
("许安的书包多少钱","other",["许安"]),
("苏禾喜欢的漫画讲了个什么故事？","other",["苏禾"]),
("阿杰那副耳机是什么颜色的","other",["阿杰"]),
("帮孟琪写一封关于咖啡的邀请信","other",["孟琪"]),
("今天外面天气咋样","other",[]),
("周航那几台蓝牙音箱都放在哪，一共有多少？","mixed",["周航"]),
("小夏买的咖啡是哪一类，顺便说下她买了几包","mixed",["小夏"]),
("苏禾不喜欢哪些水果，分别属于什么类别？","mixed",["苏禾"]),
("老程和林舟谁的自行车多，各自停在哪？","mixed",["老程","林舟"]),
("阿杰不爱喝哪些饮料，跟孟琪的偏好一样吗？","mixed",["阿杰","孟琪"]),
("许安的书包在哪儿，是什么颜色？","mixed",["许安"]),
("孟琪那些耳机都是什么类型，分别在哪里？","mixed",["孟琪"]),
("周航的键盘有多少个，跟阿杰比谁多？","mixed",["周航","阿杰"]),
("小夏什么时候买的漫画，现在收在哪里？","mixed",["小夏"]),
("苏禾最讨厌哪种牛奶，家里还剩几瓶？","mixed",["苏禾"]),
("老程的自行车是什么类型，林舟的呢？","mixed",["老程","林舟"]),
("许安的充电器有几件，分别是哪种型号？","mixed",["许安"])
]
def main():
    p=argparse.ArgumentParser();p.add_argument("--out",required=True);p.add_argument("--head",required=True);a=p.parse_args()
    out=Path(a.out);out.mkdir(exist_ok=False);path=Path(a.head)
    assert hashlib.sha256(path.read_bytes()).hexdigest()=="b4f2af968640f99ad50501b836d533c2cf42d690ba3ee99941ed1f61bfa70e34"
    with np.load(path,allow_pickle=False) as z:
        rw=z["roles"];ow=z["operations"];rc=float(z["role_cut"]);oc=float(z["operation_cut"]);labels=list(z["labels"])
    assert rc==.7 and oc==.4
    g=Graph(out/"graph.db");r=AliasResolver(IdentityBridge(AnnotationStore(Pipeline(g,Index()))))
    for i,n in enumerate(PEOPLE+OBJECTS):r.b.register("fixture","real",str(i),n)
    e=BGESmallZhEmbedder("/opt/synora-ma-bge-35bd35a");start=time.monotonic();rows=[]
    for q,kind,gold in CASES:
        ms=mentions(g.db,"fixture","real",q);qmask=norm(q)
        for lo,hi,_,_ in reversed(ms):qmask=qmask[:lo]+"某实体"+qmask[hi:]
        p=probs(encode(e,[qmask]),ow)[0];pred=labels[int(p.argmax())];ok=bool(p.max()>=oc)
        scores=probs(encode(e,[mark(norm(q),m[0],m[1]) for m in ms]),rw) if ms else []
        roles=[dict(mention=m[2],score=float(v[1]),accepted=bool(v[1]>=rc and v.argmax()==1)) for m,v in zip(ms,scores)]
        found=sorted({x["mention"] for x in roles if x["accepted"]})
        raw=sorted({x["mention"] for x in roles if x["score"]>.5})
        rows.append(dict(query=q,operation=kind,pred=pred,score=float(p.max()),accepted=ok,expected=sorted(gold),found=found,raw=raw,roles=roles))
    single=[x for x in rows if x["operation"]!="mixed"];mixed=[x for x in rows if x["operation"]=="mixed"];by=defaultdict(lambda:dict(n=0,correct=0,accepted=0,wrong_accepted=0))
    for x in single:
        s=by[x["operation"]];s["n"]+=1;s["correct"]+=int(x["pred"]==x["operation"]);s["accepted"]+=int(x["accepted"]);s["wrong_accepted"]+=int(x["accepted"] and x["pred"]!=x["operation"])
    report=dict(n=len(rows),single=len(single),mixed=len(mixed),role_cut=rc,operation_cut=oc,operation_correct=sum(x["pred"]==x["operation"] for x in single),operation_accepted=sum(x["accepted"] for x in single),wrong_accepted=sum(x["accepted"] and x["pred"]!=x["operation"] for x in single),mixed_accepted=sum(x["accepted"] for x in mixed),subject_exact=sum(x["found"]==x["expected"] for x in rows),subject_raw_exact=sum(x["raw"]==x["expected"] for x in rows),subject_positive_questions=sum(bool(x["expected"]) for x in rows),subject_positive_exact=sum(bool(x["expected"]) and x["found"]==x["expected"] for x in rows),subject_accepted=sum(bool(x["found"]) for x in rows),subject_false_unknown=sum(not x["expected"] and bool(x["found"]) for x in rows),by_operation=dict(by),seconds=time.monotonic()-start,rows=rows)
    (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k!="rows"},ensure_ascii=False))
    for x in rows:
        if x["operation"]!="mixed" and x["pred"]!=x["operation"] or x["operation"]=="mixed" and x["accepted"]:print(json.dumps({k:v for k,v in x.items() if k!="roles"},ensure_ascii=False))
    g.close()
if __name__=="__main__":main()

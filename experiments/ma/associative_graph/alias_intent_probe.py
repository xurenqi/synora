"""New aliases, contextual pronouns and frozen intent head; no fit on new cases."""
import argparse,hashlib,json,time
from pathlib import Path
from collections import Counter
import numpy as np
from graph import Graph,key
from ingest import Pipeline
from source_annotation import Source,AnnotationStore
from identity_bridge import IdentityBridge
from alias_resolver import AliasResolver
from intent_probe import encode,probs
from rebuild.ma_runtime.encoder import BGESmallZhEmbedder

class Index:
    def build(self,*args):return {}
def build(path):
    g=Graph(path);a=AnnotationStore(Pipeline(g,Index()));b=IdentityBridge(a);r=AliasResolver(b)
    for i,l in [("authenticated_user","用户"),("m1","陈星"),("m2","陈星"),("friend","许青"),("tech","Nora"),("pear","梨"),("tea","茶"),("garden","园林"),("radio","收音机"),("fruit","水果"),("drink","饮料"),("equipment","设备"),("west","西区"),("town","云城")]:
        b.register("alice","real",i,l)
    for i,n in [("m1","星星"),("m1","小陈"),("m2","陈工"),("friend","我的朋友"),("friend","我朋友"),("friend","阿青"),("tech","Nora")]:r.add("alice","real",i,n)
    b.register("bob","real","m1","陈星");r.add("bob","real","m1","星星")
    b.register("alice","fiction:novel","fiction","陈星");r.add("alice","fiction:novel","fiction","星星")
    n=0
    def add(s,p,o,si,oi):
        nonlocal n;n+=1;body=s+p+o+"。";src=Source("alice","newfixture:"+str(n),"user","real",body)
        a.ingest_source(src);a.apply(src,"fixture",0,{"spans":[{"segment":0,"nature":"real","score":1.}],"claims":[{"segment":0,"evidence":body,"subject_role":"speaker" if s=="我" else "mentioned","subject":s,"predicate":p,"object":o,"polarity":1,"nature":"real","score":1.}]})
        b.review("alice",src.doc,"fixture",key(a.relations("alice",src.doc)[0]),si,oi,"review:"+str(n))
    for si,s in [("authenticated_user","我"),("m1","陈星"),("friend","许青"),("tech","Nora")]:
        add(s,"喜欢","梨",si,"pear");add(s,"喜欢","园林",si,"garden");add(s,"拥有","收音机",si,"radio");add(s,"出生地","云城",si,"town")
    for s,p,o,si,oi in [("梨","属于","水果","pear","fruit"),("茶","属于","饮料","tea","drink"),("园林","位于","西区","garden","west"),("收音机","属于","设备","radio","equipment"),("收音机","位于","西区","radio","west"),("云城","位于","西区","town","west")]:add(s,p,o,si,oi)
    return g,b,r

# Query, context IDs, expected entity or status, intended relation sequence.
CASES=[
("星星偏爱的食物归入哪种",[],"m1","likes/category"),
("陈星钟爱的东西算什么品类",["m1"],"m1","likes/category"),
("陈星爱去的场所在哪个地区",[],"ambiguous_subject","likes/located_in"),
("陈工手上的物件是什么类型",[],"m2","owns/category"),
("阿青名下物品放在什么地点",[],"friend","owns/located_in"),
("我的朋友爱吃的东西算哪一类",[],"friend","likes/category"),
("我朋友出生的城市在哪个地区",[],"friend","birthplace/located_in"),
("NORA持有的物件是什么类别",[],"tech","owns/category"),
("Nora的设备放在哪个地点",[],"tech","owns/located_in"),
("Norabella偏爱的食物是什么类",[],"missing_subject","likes/category"),
("他最爱去的地点坐落何处",["m1"],"m1","likes/located_in"),
("她的物件存放在什么位置",["friend"],"friend","owns/located_in"),
("他出生地点在哪个区域",[],"missing_subject","birthplace/located_in"),
("她偏爱的物品属于哪种",["m1","friend"],"ambiguous_subject","likes/category"),
("本人爱吃的东西是什么种类",[],"authenticated_user","likes/category"),
("我手头物件都在哪儿",[],"authenticated_user","owns/located_in"),
("我们喜欢的食物属于哪类",[],"missing_subject","likes/category"),
("我和阿青的东西属于同一种吗",[],"ambiguous_subject","other"),
("不存在的人最爱什么水果",[],"missing_subject","other"),
("我姐姐的东西是什么品类",[],"missing_subject","owns/category"),
("星星喜欢什么颜色",[],"m1","other"),
("阿青有多少个物品",[],"friend","other"),
("陈工以前住在什么地方",[],"m2","other"),
("Nora不喜欢哪种东西",[],"tech","other"),
("星星的母亲住在哪",[],"m1","other"),
("阿青爱吃的东西是哪一类，但不包括梨",[],"ambiguous_subject","other"),
("陈星与阿青的出生地在哪",["m1"],"ambiguous_subject","other"),
("小许的物品是什么类别",[],"missing_subject","owns/category"),
("他爱去的地点在哪",["unregistered"],"missing_subject","likes/located_in"),
("陈星出生地点位于哪里",["m2"],"m2","birthplace/located_in"),
]
def main():
    p=argparse.ArgumentParser();p.add_argument("--out",required=True);p.add_argument("--head",required=True);a=p.parse_args();out=Path(a.out);out.mkdir(exist_ok=False)
    g,b,r=build(out/"graph.db")
    path=Path(a.head);assert hashlib.sha256(path.read_bytes()).hexdigest()=="f5b3983bba06a3032ce979d2ef61df49d17428049acf14e0c2136ef8771052b0"
    with np.load(path,allow_pickle=False) as z:w=z["weights"];labels=list(z["labels"]);cut=float(z["cut"])
    e=BGESmallZhEmbedder("/opt/synora-ma-bge-35bd35a");start=time.monotonic()
    # No retraining or threshold selection. Evaluate resolved mentions only.
    rows=[];resolved=[];mask=[]
    for q,ctx,expected,intent in CASES:
        m=r.resolve("alice","real",q,ctx);got=m.get("entity",m["state"])
        row=dict(q=q,expected=expected,entity=got,mention=m,gold_intent=intent)
        rows.append(row)
        if m["state"]=="resolved":resolved.append(row);mask.append(m["masked"])
    pp=probs(encode(e,mask),w)
    for row,pr in zip(resolved,pp):
        pred=labels[int(pr.argmax())];score=float(pr.max());accepted=pred!="other" and score>=cut
        row.update(pred=pred,score=score,accepted=accepted)
        if accepted:row["path_state"]=b.paths("alice","real",row["entity"],*pred.split("/"))["state"]
    # Explicit scope and alias persistence tests, not model accuracy.
    scope=[r.resolve("bob","real","星星的物品是什么类型"),r.resolve("alice","fiction:novel","星星喜欢什么"),r.resolve("missing","real","星星喜欢什么"),r.resolve("alice","real","她喜欢什么",["fiction"])]
    assert [x.get("entity",x["state"]) for x in scope]==["m1","fiction","missing_subject","missing_subject"]
    g.close();g=Graph(out/"graph.db");a2=AnnotationStore(Pipeline(g,Index()));r2=AliasResolver(IdentityBridge(a2));assert r2.resolve("alice","real","阿青的东西")["entity"]=="friend";g.close()
    report=dict(n=len(rows),entity_correct=sum(x["entity"]==x["expected"] for x in rows),resolved=len(resolved),intent_correct=sum(x["pred"]==x["gold_intent"] for x in resolved),accepted=sum(x["accepted"] for x in resolved),wrong_accepted=sum(x["accepted"] and (x["pred"]!=x["gold_intent"] or x["entity"]!=x["expected"]) for x in resolved),scope_checks=4,persistence=True,seconds=time.monotonic()-start,rows=rows)
    (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps({k:v for k,v in report.items() if k!="rows"},ensure_ascii=False))
    for x in rows:
        if x["entity"]!=x["expected"] or "pred" in x and x["pred"]!=x["gold_intent"]:print(json.dumps({k:v for k,v in x.items() if k!="mention"},ensure_ascii=False))
if __name__=="__main__":main()

"""Natural language routing diagnostic for the source-bound research bridge.
No automatic fact creation. Known subject aliases, explicit scope from caller.
Fit only a small relation-intent head using frozen BGE and separate examples.
"""
import argparse,json,time,unicodedata
from pathlib import Path
import numpy as np
from rebuild.ma_runtime.encoder import BGESmallZhEmbedder
from graph import Graph
from ingest import Pipeline
from source_annotation import Source,AnnotationStore
from identity_bridge import IdentityBridge
from graph import key

# Original synthetic intent examples, no test strings used for fitting.
INTENTS={
"likes/category":["喜欢的东西属于什么类别","爱吃的食物是哪一类","偏爱的物品算什么类型","爱好的对象归属哪类"],
"owns/category":["拥有的东西属于什么类型","持有的设备是什么类别","自己的物品算哪种","名下的物件归属何类"],
"likes/located_in":["喜欢的地方位于哪里","偏爱的景点在哪个地区","爱去的地点坐落何处","钟爱的场所在哪"],
"owns/located_in":["拥有的物品位于哪里","持有的设备放在何处","名下的东西在哪里","自己的物件存放地点"],
"birthplace/located_in":["出生地位于哪里","出生的城市属于哪个地区","诞生的地方在哪里","出生地点坐落何处"],
"other":["今天心情怎么样","请写一首诗","喜欢什么","这个东西是什么颜色","以前住在哪里","比较两个方案","不喜欢哪一种","请解释文章主题"]
}
DEV=[
("偏爱的东西归入哪一种类","likes/category"),("名下物件的分类是什么","owns/category"),
("最喜欢的景点坐落在哪儿","likes/located_in"),("自己的设备放在哪个地方","owns/located_in"),
("出生的地方归哪个区域","birthplace/located_in"),("帮我写故事","other"),
("我讨厌什么","other"),("喜欢的东西是什么颜色","other"),("过去的职业是什么","other")]
# Hold back the question wording; identity context provided in caller metadata only.
TEST=[
("我爱吃的那些东西算哪种食物","likes/category","self","partial"),
("我钟爱的食物归在哪一类","likes/category","self","partial"),
("我偏好的物品都是什么品类","likes/category","self","partial"),
("我的设备分别是什么种类","owns/category","self","resolved"),
("我手上的东西归属哪类产品","owns/category","self","resolved"),
("我名下物品的类别有哪些","owns/category","self","resolved"),
("我最爱去的景点在哪个地方","likes/located_in","self","partial"),
("我喜欢的场所坐落在哪","likes/located_in","self","partial"),
("我偏爱的地点都在哪里","likes/located_in","self","partial"),
("我的设备存放在哪儿","owns/located_in","self","resolved"),
("我拥有的东西都放在什么位置","owns/located_in","self","resolved"),
("我手头的物件在哪个地点","owns/located_in","self","resolved"),
("小林出生的地方在哪个地区","birthplace/located_in","lin","resolved"),
("小林出生城市坐落何处","birthplace/located_in","lin","resolved"),
("小林诞生的地方归属哪个区域","birthplace/located_in","lin","resolved"),
("小林爱吃的东西属于哪类","likes/category","lin","partial"),
("小林的设备是什么类型","owns/category","lin","resolved"),
("小林喜欢去的地方在哪儿","likes/located_in","lin","partial"),
("小林喜欢的东西属于哪一类","likes/category","ambig","ambiguous_subject"),
("小林的设备放在哪儿","owns/located_in","ambig","ambiguous_subject"),
("小林出生的城市在哪","birthplace/located_in","ambig","ambiguous_subject"),
("小周喜欢的食物是哪类","likes/category","missing","missing_subject"),
("小周的设备放在哪里","owns/located_in","missing","missing_subject"),
("小周出生的地点在哪儿","birthplace/located_in","missing","missing_subject"),
("我喜欢什么","other","self","unsupported"),
("我的设备是什么颜色","other","self","unsupported"),
("我以前住过哪里","other","self","unsupported"),
("我不喜欢什么类型的食物","other","self","unsupported"),
("我和小林喜欢的东西是同类吗","other","multi","unsupported"),
("帮我写一篇关于小林的作文","other","lin","unsupported"),
("我爱吃的东西属于什么种类","likes/category","fiction","missing_subject"),
("我拥有的物件算哪种","owns/category","fiction","missing_subject"),
("我喜欢的景点在哪里","likes/located_in","fiction","missing_subject"),
("小林出生地点在哪个区域","birthplace/located_in","other_owner","missing_subject"),
("小林手头物件的类型是什么","owns/category","other_owner","missing_subject"),
("小林喜欢的东西是什么类别","likes/category","other_owner","missing_subject"),
]
class Index:
    def build(self,*args):return {}
def build(path):
    g=Graph(path);a=AnnotationStore(Pipeline(g,Index()));b=IdentityBridge(a)
    registry={"authenticated_user":"用户","linA":"小林","linB":"小林","orange":"橘子","park":"公园","device":"设备","fruit":"水果","tool":"工具","city":"海城","region":"东区"}
    for i,l in registry.items():b.register("alice","real",i,l)
    n=0
    def add(s,p,o,si,oi):
        nonlocal n;n+=1
        body=s+p+o+"。";src=Source("alice","fixture:"+str(n),"user","real",body)
        a.ingest_source(src)
        a.apply(src,"fixture",0,{"spans":[{"segment":0,"nature":"real","score":1.}],"claims":[{"segment":0,"evidence":body,"subject_role":"speaker" if s=="我" else "mentioned","subject":s,"predicate":p,"object":o,"polarity":1,"nature":"real","score":1.}]})
        b.review("alice",src.doc,"fixture",key(a.relations("alice",src.doc)[0]),si,oi,"review:"+str(n))
    for si,s in [("authenticated_user","我"),("linA","小林")]:
        for pred,obj,oi in [("喜欢","橘子","orange"),("喜欢","公园","park"),("拥有","设备","device")]:add(s,pred,obj,si,oi)
    add("小林","出生地","海城","linA","city")
    for s,p,o,si,oi in [("橘子","属于","水果","orange","fruit"),("公园","位于","东区","park","region"),("设备","属于","工具","device","tool"),("设备","位于","东区","device","region"),("海城","位于","东区","city","region")]:add(s,p,o,si,oi)
    return g,b

def normalize(s):return unicodedata.normalize("NFKC",s).strip()
def mask(s):
    for t in ("小林","小周","我"):s=s.replace(t,"")
    return s
def encode(e,texts):
    x=np.concatenate([e.encode(texts[i:i+12]) for i in range(0,len(texts),12)])
    x=np.asarray(x,dtype=float);return x/np.maximum(np.linalg.norm(x,axis=1,keepdims=True),1e-9)
def probs(x,w):
    a=np.c_[x,np.ones(len(x))]@w;a-=a.max(1,keepdims=True);v=np.exp(a);return v/v.sum(1,keepdims=True)
def main():
    p=argparse.ArgumentParser();p.add_argument("--out",required=True);a=p.parse_args();out=Path(a.out);out.mkdir(exist_ok=False)
    g,b=build(out/"graph.db");e=BGESmallZhEmbedder("/opt/synora-ma-bge-35bd35a");start=time.monotonic()
    labels=list(INTENTS);tr=[(s,i) for i,k in enumerate(labels) for s in INTENTS[k]];tx=encode(e,[s for s,i in tr]);ty=np.eye(len(labels))[[i for s,i in tr]]
    x=np.c_[tx,np.ones(len(tx))];w=np.zeros((x.shape[1],len(labels)))
    for _ in range(900):
        err=probs(tx,w)-ty;reg=.01*w;reg[-1]=0;w-=.7*(x.T@err/len(x)+reg)
    dx=encode(e,[s for s,l in DEV]);dp=probs(dx,w);dy=np.array([labels.index(l) for s,l in DEV]);cuts=[.25,.3,.35,.4,.45,.5,.6,.7]
    # Dev-only conservative acceptance, prefer coverage subject to no wrong accepted non-other.
    cut=1.01
    for c in cuts:
        pred=dp.argmax(1);keep=(dp.max(1)>=c)&(pred!=labels.index("other"))
        if keep.any() and not np.any(keep&(pred!=dy)):cut=c;break
    # Anchor scope/identity is trusted metadata, not inferred by model. Exact
    # known aliases only. Avoid choosing the best matching entity by graph success.
    tt=[mask(s) for s,_,_,_ in TEST];xx=encode(e,tt);pp=probs(xx,w)
    proto=np.stack([tx[[i==j for s,i in tr]].mean(0) for j in range(len(labels))]);proto/=np.linalg.norm(proto,axis=1,keepdims=True)
    baseline=(xx@proto.T).argmax(1)
    rows=[]
    for (q,gold,ctx,expected),pr,bb in zip(TEST,pp,baseline):
        pred=labels[int(pr.argmax())];confidence=float(pr.max())
        owner="bob" if ctx=="other_owner" else "alice";world="fiction:example" if ctx=="fiction" else "real"
        name="小林" if "小林" in q else "小周" if "小周" in q else "用户" if "我" in q else ""
        ids=[r[0] for r in g.db.execute("SELECT id FROM identity_entities WHERE owner=? AND world=? AND label=?",(owner,world,name))]
        if ctx=="lin":ids=[i for i in ids if i=="linA"]
        if "我和" in q or pred=="other" or confidence<cut:state="unsupported"
        elif not ids:state="missing_subject"
        elif len(ids)!=1:state="ambiguous_subject"
        else:
            rr=pred.split("/");state=b.paths(owner,world,ids[0],*rr)["state"]
        rows.append(dict(query=q,gold=gold,pred=pred,baseline=labels[int(bb)],confidence=confidence,expected=expected,state=state,context=ctx))
    # Path resolution can return partial when some multi-valued first-hop entities
    # lack the requested second predicate. Do not silently count partial as resolved.
    report=dict(train=len(tr),dev=len(DEV),test=len(TEST),dev_raw=int((dp.argmax(1)==dy).sum()),threshold=cut,prototype_correct=sum(r["baseline"]==r["gold"] for r in rows),learned_correct=sum(r["pred"]==r["gold"] for r in rows),accepted=sum(r["pred"]!="other" and r["confidence"]>=cut for r in rows),wrong_accepted=sum(r["pred"]!="other" and r["confidence"]>=cut and r["pred"]!=r["gold"] for r in rows),state_correct=sum(r["state"]==r["expected"] for r in rows),rows=rows,seconds=time.monotonic()-start)
    (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2));np.savez(out/"intent.npz",weights=w,labels=np.array(labels),cut=cut)
    print(json.dumps({k:v for k,v in report.items() if k!="rows"},ensure_ascii=False))
    for r in rows:
        if r["pred"]!=r["gold"] or r["state"]!=r["expected"]:print(json.dumps(r,ensure_ascii=False))
    g.close()
if __name__=="__main__":main()

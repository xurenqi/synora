"""Research diagnostic: separate mention roles and query operation.
Frozen BGE; original synthetic, template-disjoint splits. No factual writes.
"""
import argparse,json,time,re
from pathlib import Path
import numpy as np
from graph import Graph
from ingest import Pipeline
from source_annotation import AnnotationStore
from identity_bridge import IdentityBridge
from alias_resolver import AliasResolver,norm
from intent_probe import encode,probs
from rebuild.ma_runtime.encoder import BGESmallZhEmbedder

class Index:
    def build(self,*args):return {}
def head(x,y,n):
    a=np.c_[x,np.ones(len(x))];w=np.zeros((a.shape[1],n));t=np.eye(n)[y]
    for _ in range(900):
        reg=.01*w;reg[-1]=0
        w-=.7*(a.T@(probs(x,w)-t)/len(x)+reg)
    return w
def pick_cut(p,y,other=None):
    pred=p.argmax(1)
    for c in (.3,.4,.5,.6,.7,.8,.9):
        keep=p.max(1)>=c
        if other is not None:keep &= pred!=other
        if keep.any() and not np.any(keep&(pred!=y)):return c
    return 1.01
# A = subject mention, B = object/category mention. '?' = unknown subject.
# Templates differ by split. Positions are fixed before inference, not inferred from gold.
TRAIN=[
("A的B属于什么种类","category"),("A爱吃的B归入哪类","category"),("A拥有的B是什么类型","category"),
("A把B放在哪儿","location"),("A偏爱的B坐落何处","location"),("A的B在哪里","location"),
("A一共有多少B","count"),("A有几件B","count"),("A拥有B的数量是多少","count"),
("A和B谁更喜欢音乐","compare"),("A与B的偏好一样吗","compare"),("比较A和B的设备","compare"),
("A不喜欢哪种B","negative"),("A讨厌哪些B","negative"),("A没有买过什么B","negative"),
("A的B是什么颜色","other"),("帮A写一篇关于B的文章","other"),("A昨天为何提到B","other"),
("?喜欢哪类B","category"),("?的B存放地点在哪","location"),("?有多少B","count")]
DEV=[("A持有的B算哪一种","category"),("A爱去的B在哪个地区","location"),("A手头B总数多少","count"),("A和B的东西相同吗","compare"),("A从未喜欢过哪些B","negative"),("A的B值多少钱","other"),("?偏爱什么类型的B","category")]
TEST=[("A手里的B归属哪个品类","category"),("A钟爱的B算哪类事物","category"),("A名下的B是何种物件","category"),
("A的B存放于哪个地点","location"),("A常去的B位于哪个区域","location"),("A所持的B如今在何处","location"),
("A的B加起来有几件","count"),("A到底买了多少个B","count"),("A名下B共有几台","count"),
("A比B更喜欢哪种音乐","compare"),("A及B的爱好是否一致","compare"),("A跟B谁的收藏更多","compare"),
("A最不愿意购买哪种B","negative"),("A有哪些B是不喜欢的","negative"),("A拒绝过什么B","negative"),
("请描述A的B外观","other"),("A谈论B时是什么心情","other"),("A什么时候卖掉B","other"),
("?钟爱的B是什么品类","category"),("?拥有的B在哪里存放","location"),("?收藏了几件B","count")]
LABELS=["category","location","count","compare","negative","other"]
NAMES=[("叶明","手表"),("顾宁","茶叶"),("唐雨","花园"),("温岚","相机")]
def examples(templates,pairs):
    out=[]
    for t,kind in templates:
        for a,b in pairs:
            q=t.replace("A",a).replace("B",b).replace("?","陌生访客")
            # Comparison has two subject mentions. Other cases use subject/argument distinction.
            out.append((q,kind,a if "A" in t else None,b,kind=="compare"))
    return out
def registry_examples(g,r,owner,world,pairs):
    for j,(a,b) in enumerate(pairs):
        r.b.register(owner,world,"person"+str(j),a)
        r.b.register(owner,world,"thing"+str(j),b)
        r.add(owner,world,"person"+str(j),"小"+a[0])
def mentions(db,owner,world,q):
    text=norm(q);names={}
    for i,a in db.execute("SELECT id,label FROM identity_entities WHERE owner=? AND world=? UNION ALL SELECT entity,alias FROM identity_aliases WHERE owner=? AND world=?",(owner,world,owner,world)):
        names.setdefault(norm(a),set()).add(i)
    raw=[]
    for a,ids in names.items():
        for m in re.finditer(re.escape(a),text):raw.append((m.start(),m.end(),a,sorted(ids)))
    chosen=[]
    for v in sorted(raw,key=lambda m:(-(m[1]-m[0]),m[0])):
        if not any(v[0]<m[1] and m[0]<v[1] for m in chosen):chosen.append(v)
    return sorted(chosen)
def mark(q,a,z):return q[:a]+"【候选】"+q[a:z]+"【结束】"+q[z:]
def role_data(ex):
    texts=[];y=[]
    for q,k,a,b,comp in ex:
        for name,positive in [(a,True),(b,comp)]:
            if name:
                pos=q.index(name);texts.append(mark(q,pos,pos+len(name)));y.append(int(positive))
    return texts,np.array(y)
def main():
    p=argparse.ArgumentParser();p.add_argument("--out",required=True);a=p.parse_args();out=Path(a.out);out.mkdir(exist_ok=False)
    g=Graph(out/"graph.db");r=AliasResolver(IdentityBridge(AnnotationStore(Pipeline(g,Index()))))
    registry_examples(g,r,"fixture","real",NAMES[2:])
    tr=examples(TRAIN,NAMES[:1]);dv=examples(DEV,NAMES[1:2]);te=examples(TEST,NAMES[2:])
    e=BGESmallZhEmbedder("/opt/synora-ma-bge-35bd35a");start=time.monotonic()
    rt,ry=role_data(tr);dt,dy=role_data(dv)
    rw=head(encode(e,rt),ry,2);rp=probs(encode(e,dt),rw);rc=pick_cut(rp,dy)
    # Mask mention strings in operation examples to limit name memorization.
    def masked(ex):return [q.replace(a,"某实体").replace(b,"某实体") if a else q.replace(b,"某实体") for q,k,a,b,c in ex]
    ow=head(encode(e,masked(tr)),np.array([LABELS.index(x[1]) for x in tr]),len(LABELS))
    op=probs(encode(e,masked(dv)),ow);oc=pick_cut(op,np.array([LABELS.index(x[1]) for x in dv]))
    rows=[]
    for q,k,a,b,comp in te:
        ms=mentions(g.db,"fixture","real",q)
        ps=probs(encode(e,[mark(norm(q),m[0],m[1]) for m in ms]),rw) if ms else []
        roles=[dict(mention=m[2],ids=m[3],score=float(v[1]),subject=bool(v[1]>=rc and v.argmax()==1)) for m,v in zip(ms,ps)]
        pred=probs(encode(e,[masked([(q,k,a,b,comp)])[0]]),ow)[0]
        # Gold-masked operation classification is diagnostic only; run registry mask too.
        qmask=norm(q)
        for lo,hi,_,_ in reversed(ms):qmask=qmask[:lo]+"某实体"+qmask[hi:]
        live=probs(encode(e,[qmask]),ow)[0]
        op_label=LABELS[int(live.argmax())];accepted=bool(live.max()>=oc)
        expected={a} if a else set()
        if comp:expected.add(b)
        found={x["mention"] for x in roles if x["subject"]}
        rows.append(dict(query=q,expected=sorted(expected),found=sorted(found),operation=k,pred=op_label,accepted=accepted,oracle_mask_pred=LABELS[int(pred.argmax())],roles=roles))
    rep=dict(train_questions=len(tr),dev_questions=len(dv),test_questions=len(te),role_cut=rc,operation_cut=oc,subject_exact=sum(x["expected"]==x["found"] for x in rows),operation_correct=sum(x["operation"]==x["pred"] for x in rows),accepted=sum(x["accepted"] for x in rows),wrong_accepted=sum(x["accepted"] and x["operation"]!=x["pred"] for x in rows),unknown_subject_false=sum(not x["expected"] and bool(x["found"]) for x in rows),rows=rows,seconds=time.monotonic()-start)
    (out/"report.json").write_text(json.dumps(rep,ensure_ascii=False,indent=2));np.savez(out/"heads.npz",roles=rw,operations=ow,role_cut=rc,operation_cut=oc,labels=np.array(LABELS))
    print(json.dumps({k:v for k,v in rep.items() if k!="rows"},ensure_ascii=False))
    for x in rows:
        if x["expected"]!=x["found"] or x["operation"]!=x["pred"]:print(json.dumps({k:v for k,v in x.items() if k!="roles"},ensure_ascii=False))
    g.close()
if __name__=="__main__":main()

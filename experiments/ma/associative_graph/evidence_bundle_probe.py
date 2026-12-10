"""New, independently authored query wording and fixture evidence.
Query plans are explicitly supplied, not inferred by a language model.
Test the contract, including original quotes and historical validity.
"""
import argparse,json,time
from pathlib import Path
from graph import Graph,key
from ingest import Pipeline
from source_annotation import Source,AnnotationStore
from identity_bridge import IdentityBridge
from evidence_bundle import EvidenceBundle

class Index:
    def build(self,*args):return {}
def main():
    p=argparse.ArgumentParser();p.add_argument("--out",required=True);a=p.parse_args();out=Path(a.out);out.mkdir(exist_ok=False)
    g=Graph(out/"graph.db");store=AnnotationStore(Pipeline(g,Index()));b=IdentityBridge(store);eb=EvidenceBundle(b)
    owner="test";world="real";labels={"qing-a":"小青","qing-b":"小青"}
    entities=["晓棠","祁远","木夕","晨露","小青","橘红茶","梅子","黑咖啡","白茶","青梅园","白鹿馆","东桥","南岭","摄像机","收纳盒","饮料","水果","器材","文具","银港","松原","新城","旧城","雨伞"]
    for n in entities:
        if n!="小青":b.register(owner,world,n,n)
    for i,n in labels.items():b.register(owner,world,i,n)
    docs={};ids={}
    def claim(ref,body,s,pred,o,pol=1,interval=None,subject_id=None,who=owner,w=world,mode="real",review=True):
        src=Source(who,ref,"user",mode,body);store.ingest_source(src)
        if not review:return
        payload={"spans":[{"segment":0,"nature":mode,"score":1.}],"claims":[{"segment":0,"evidence":body,"subject_role":"mentioned","subject":s,"predicate":pred,"object":o,"polarity":pol,"nature":mode,"score":1.}]}
        store.apply(src,"fixture",0,payload)
        cid=b.review(who,src.doc,"fixture",key(store.relations(who,src.doc)[0]),subject_id or s,o,"review:"+ref)
        if interval:eb.set_interval(who,w,cid,*interval,"time:"+ref)
        docs[ref]=body;ids[ref]=cid
    claim("a1","晓棠最爱喝橘红茶。","晓棠","喜欢","橘红茶")
    claim("a2","橘红茶是一种饮料。","橘红茶","属于","饮料")
    claim("a3","晓棠不喜欢梅子。","晓棠","喜欢","梅子",-1)
    claim("a4","梅子归为水果。","梅子","属于","水果")
    claim("a5","晓棠不喜欢黑咖啡。","晓棠","喜欢","黑咖啡",-1)
    claim("a6","晓棠说自己喜欢黑咖啡。","晓棠","喜欢","黑咖啡")
    claim("a7","黑咖啡属于饮料。","黑咖啡","属于","饮料")
    claim("b1","祁远喜欢青梅园。","祁远","喜欢","青梅园")
    claim("b2","青梅园位于东桥。","青梅园","位于","东桥")
    claim("b3","祁远喜欢白鹿馆。","祁远","喜欢","白鹿馆")
    claim("c1","木夕拥有摄像机。","木夕","拥有","摄像机")
    claim("c2","摄像机属于器材。","摄像机","属于","器材")
    claim("c3","木夕没有收纳盒。","木夕","拥有","收纳盒",-1)
    claim("c4","收纳盒属于文具。","收纳盒","属于","文具")
    claim("c5","猜测木夕拥有雨伞。","木夕","拥有","雨伞",mode="speculation",review=False)
    claim("d1","晨露出生在银港。","晨露","出生地","银港")
    claim("d2","晨露出生在松原。","晨露","出生地","松原")
    claim("d3","银港位于新城。","银港","位于","新城")
    claim("d4","松原位于旧城。","松原","位于","旧城")
    claim("e1","2025年1月到2026年1月前，摄像机位于旧城。","摄像机","位于","旧城",interval=("2025-01-01","2026-01-01"))
    claim("e2","从2026年1月起，摄像机位于新城。","摄像机","位于","新城",interval=("2026-01-01",None))
    claim("f1","小青喜欢白茶。","小青","喜欢","白茶",subject_id="qing-a")
    claim("f2","白茶属于饮料。","白茶","属于","饮料")
    claim("f3","小青喜欢梅子。","小青","喜欢","梅子",subject_id="qing-b")
    claim("f4","在故事中，晓棠喜欢梅子。","晓棠","喜欢","梅子",mode="fiction",review=False)
    for n in ("晓棠","梅子"):b.register("other",world,n,n)
    claim("other1","晓棠喜欢梅子。","晓棠","喜欢","梅子",who="other")
    claim("g1","白鹿馆位于南岭。","白鹿馆","位于","南岭")
    b.withdraw(owner,world,ids["g1"])
    # label: natural query, explicitly provided query plan, expected state, evidence refs.
    def q(text,subjects,r1,r2=None,obj=None,pol=1,asof=None,state="complete",refs=(),scope=owner):
        return (text,dict(owner=scope,world=world,subjects=subjects,r1=r1,r2=r2,object_=obj,polarity=pol,asof=asof),state,set(refs))
    cases=[
      q("晓棠爱喝的橘红茶是哪类？",["晓棠"],"likes","category","橘红茶",refs=["a1","a2"]),
      q("晓棠是不是喜欢梅子？",["晓棠"],"likes",obj="梅子",state="opposite_premise",refs=["a3"]),
      q("晓棠不吃的梅子归哪类？",["晓棠"],"likes","category","梅子",-1,refs=["a3","a4"]),
      q("晓棠到底爱不爱黑咖啡？",["晓棠"],"likes",obj="黑咖啡",state="conflict",refs=["a5","a6"]),
      q("晓棠喜欢黑咖啡这说法能确认吗？",["晓棠"],"likes","category","黑咖啡",state="conflict",refs=["a5","a6"]),
      q("祁远常去的青梅园在哪一带？",["祁远"],"likes","located_in","青梅园",refs=["b1","b2"]),
      q("祁远喜欢去的每个地方都在哪？",["祁远"],"likes","located_in",state="partial",refs=["b1","b2","b3"]),
      q("祁远最爱去的白鹿馆在哪？",["祁远"],"likes","located_in","白鹿馆",state="partial",refs=["b3"]),
      q("木夕的摄像机算什么东西？",["木夕"],"owns","category","摄像机",refs=["c1","c2"]),
      q("木夕手里有没有收纳盒？",["木夕"],"owns",obj="收纳盒",state="opposite_premise",refs=["c3"]),
      q("木夕没买的收纳盒算什么类别？",["木夕"],"owns","category","收纳盒",-1,refs=["c3","c4"]),
      q("木夕的雨伞是不是他的？",["木夕"],"owns",obj="雨伞",state="missing"),
      q("晨露究竟在哪里出生？",["晨露"],"birthplace",state="conflict",refs=["d1","d2"]),
      q("晨露出生地银港在哪一带？",["晨露"],"birthplace","located_in","银港",state="conflict",refs=["d1","d2"]),
      q("木夕去年六月的摄像机在哪？",["木夕"],"owns","located_in","摄像机",asof="2025-06-01",refs=["c1","e1"]),
      q("木夕今年六月的摄像机在哪？",["木夕"],"owns","located_in","摄像机",asof="2026-06-01",refs=["c1","e2"]),
      q("木夕的摄像机在哪个城市？没说日期",["木夕"],"owns","located_in","摄像机",state="time_unspecified",refs=["c1","e1","e2"]),
      q("摄像机在2026年元旦的位置是什么？",["摄像机"],"located_in",asof="2026-01-01",refs=["e2"]),
      q("2024年摄像机在哪儿？",["摄像机"],"located_in",asof="2024-06-01",state="missing"),
      q("小青最爱喝的东西算哪类？",["qing-a","qing-b"],"likes","category",state="ambiguous_subject"),
      q("说的是第一位小青，白茶算什么饮品？",["qing-a"],"likes","category","白茶",refs=["f1","f2"]),
      q("第二位小青喜欢的梅子是何种食物？",["qing-b"],"likes","category","梅子",refs=["f3","a4"]),
      q("那个人喜欢喝什么？还没确定是谁",[],"likes",state="unknown_subject"),
      q("晓棠喜欢梅子吗？只查另一个账号的记录",["晓棠"],"likes",obj="梅子",scope="other",refs=["other1"]),
      q("晓棠不爱吃梅子这事是真的吗？",["晓棠"],"likes",obj="梅子",pol=-1,refs=["a3"]),
      q("小青喜欢白茶还是梅子？是哪位小青不清楚",["qing-a","qing-b"],"likes",state="ambiguous_subject"),
    ]
    g.close();g=Graph(out/"graph.db");eb=EvidenceBundle(IdentityBridge(AnnotationStore(Pipeline(g,Index()))))
    rows=[];start=time.monotonic()
    for text,plan,state,expected in cases:
        r=eb.read(**plan);got={x["source_ref"] for x in r["evidence"]}
        assert all(x["quote"]==docs[x["source_ref"]] for x in r["evidence"])
        assert not r["query_plan_verified"]
        rows.append(dict(query=text,expected_state=state,state=r["state"],expected_refs=sorted(expected),refs=sorted(got),correct_state=state==r["state"],correct_evidence=got==expected,bundle=r))
    report=dict(n=len(rows),state_correct=sum(x["correct_state"] for x in rows),evidence_exact=sum(x["correct_evidence"] for x in rows),joint=sum(x["correct_state"] and x["correct_evidence"] for x in rows),gold=sum(len(x["expected_refs"]) for x in rows),returned=sum(len(x["refs"]) for x in rows),matched=sum(len(set(x["expected_refs"])&set(x["refs"])) for x in rows),seconds=time.monotonic()-start,states={s:sum(x["state"]==s for x in rows) for s in sorted({x["state"] for x in rows})},rows=rows)
    (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps({k:v for k,v in report.items() if k!="rows"},ensure_ascii=False))
    for x in rows:
        if not (x["correct_state"] and x["correct_evidence"]):print(json.dumps({k:v for k,v in x.items() if k!="bundle"},ensure_ascii=False))
    g.close()
if __name__=="__main__":main()

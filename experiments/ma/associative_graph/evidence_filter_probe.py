"""Same-budget evidence retrieval diagnostic; no answer generation.
R1 frozen baseline vs semantic anchor retrieval vs bounded verified graph expansion.
All annotations are synthetic reviewed fixtures. Query gold is scoring-only.
"""
import argparse,hashlib,json,time
from pathlib import Path
import numpy as np
from graph import Graph,key
from ingest import Pipeline
from source_annotation import Source,AnnotationStore
from identity_bridge import IdentityBridge
from alias_resolver import AliasResolver
from role_operation_probe import mentions,Index
from target_context_probe import cue
from token_role_probe import features
from intent_probe import probs,encode
from rebuild.ma_runtime.retrieval import signals,rank_weighted_rrf,cognitive_feature_vector_v2
from rebuild.ma_runtime.encoder import BGESmallZhEmbedder
from rebuild.ma_runtime.ranker import PARAMETERS
from tokenizers import Tokenizer
from evidence_filter_cases import DOCS,ENTITIES,QUESTIONS

OWNER="fixture";WORLD="real"
def build(path):
 g=Graph(path);s=AnnotationStore(Pipeline(g,Index()));b=IdentityBridge(s);r=AliasResolver(b)
 for n in ENTITIES:b.register(OWNER,WORLD,n,n)
 docmap={}
 for i,(body,sub,pred,obj,pol,mode,accept) in enumerate(DOCS):
  src=Source(OWNER,"fixture:"+str(i),"user",mode,body);s.ingest_source(src);docmap[src.doc]=i
  if not accept:continue
  payload={"spans":[{"segment":0,"nature":"real","score":1.}],"claims":[{"segment":0,"evidence":body,"subject_role":"mentioned","subject":sub,"predicate":pred,"object":obj,"polarity":pol,"nature":"real","score":1.}]}
  s.apply(src,"fixture",0,payload)
  c=s.relations(OWNER,src.doc)[0];b.review(OWNER,src.doc,"fixture",key(c),sub,obj,"review:"+str(i))
 return g,b,r,docmap
def measure(rows,k,n):
 stats=dict(answerable=0,complete=0,hit=0,gold=0,gold_total=0,forbidden=0,forbidden_questions=0,unanswerable=0,unanswerable_forbidden=0,docs_returned=0)
 for x in rows:
  chosen=set(x[k][:n]);gold=set(x["gold"]);bad=set(x["forbidden"]);stats["docs_returned"]+=len(chosen)
  stats["forbidden"]+=len(chosen&bad);stats["forbidden_questions"]+=bool(chosen&bad)
  if gold:
   stats["answerable"]+=1;stats["hit"]+=bool(chosen&gold);stats["complete"]+=gold<=chosen;stats["gold"]+=len(chosen&gold);stats["gold_total"]+=len(gold)
  else:
   stats["unanswerable"]+=1;stats["unanswerable_forbidden"]+=bool(chosen&bad)
 return stats
def compatibility(q,cs,claims,links,anchors,intent):
 # A proposed route is not proof of query intent. Explicit intermediate
 # mentions constrain the path even when the proposed ownership is absent.
 if intent=="other":return [],"unsupported"
 p1,p2=intent.split("/")
 mids={c[2] for c in claims.values() if c[1]==p1}|{c[0] for c in claims.values() if c[1]==p2}
 explicit=set(cs)&mids
 pairs=[];partial=False;conflict=False
 for subject in anchors:
  first=[(cid,c) for cid,c in claims.items() if c[0]==subject and c[1]==p1]
  if explicit:first=[(cid,c) for cid,c in first if c[2] in explicit]
  for cid,c in first:
   if c[4]!=1:continue
   if any(x[0]==c[0] and x[1]==c[1] and x[2]==c[2] and x[4]==-1 for x in claims.values()):conflict=True;continue
   nxt=[]
   for x,y in links:
    if x!=cid:continue
    b=claims[y]
    if b[0]==c[2] and b[1]==p2 and b[4]==1:
     if any(z[0]==b[0] and z[1]==b[1] and z[2]==b[2] and z[4]==-1 for z in claims.values()):conflict=True;continue
     nxt.append(b[3]);pairs.append((c[3],b[3]))
   if not nxt:partial=True
 if conflict:return [],"conflict"
 if partial:return pairs,"partial"
 if not pairs:return [],"missing"
 return pairs,"resolved"

def main():
 p=argparse.ArgumentParser();p.add_argument("--out",required=True);p.add_argument("--head",required=True);a=p.parse_args();out=Path(a.out);out.mkdir(exist_ok=False)
 g,b,r,docmap=build(out/"graph.db");eligible=[i for i,d in enumerate(DOCS) if d[5]=="real"]
 docs=[x[0] for x in DOCS];params=json.loads(PARAMETERS.read_text())
 path=Path(a.head);assert hashlib.sha256(path.read_bytes()).hexdigest()=="19bd01e79889b18ed8456ec41c46088143d22398e896c8d53382b8199cfdf5cb"
 with np.load(path,allow_pickle=False) as z:w=z["span"]
 assert hashlib.sha256(Path("intent-probe-v1/intent.npz").read_bytes()).hexdigest()=="f5b3983bba06a3032ce979d2ef61df49d17428049acf14e0c2136ef8771052b0"
 with np.load("intent-probe-v1/intent.npz",allow_pickle=False) as z:
  iw=z["weights"];il=list(z["labels"]);ic=float(z["cut"])
 e=BGESmallZhEmbedder("/opt/synora-ma-bge-35bd35a");root=Path("/opt/synora-ma-bge-35bd35a")
 matches=[p for p in root.glob("**/*.json") if p.stat().st_size<10_000_000 and hashlib.sha256(p.read_bytes()).hexdigest()=="48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26"]
 assert len(matches)==1;tok=Tokenizer.from_file(str(matches[0]));start=time.monotonic()
 # Build all relation edges before seeing any query; never use gold to retrieve.
 claimrows=list(g.db.execute("SELECT id,subject,predicate,object,doc,polarity FROM identity_claims WHERE owner=? AND world=? AND status='accepted'",(OWNER,WORLD)))
 claims={x[0]:(x[1],x[2],x[3],docmap[x[4]],x[5]) for x in claimrows}
 links=list(g.db.execute("SELECT src,dst FROM identity_links WHERE owner=? AND world=?",(OWNER,WORLD)))
 outgoing={n:[] for n in ENTITIES}
 for cid,(s,p,o,d,pol) in claims.items():outgoing[s].append((cid,d,pol))
 cases=[(q,list(dict.fromkeys(m[2] for m in mentions(g.db,OWNER,WORLD,q))),[]) for q,_,_ in QUESTIONS]
 xx,_,groups=features(e,tok,cases);scores=probs(xx[1],w);rows=[]
 for j,((q,cs,_,ix),(_,gold,bad)) in enumerate(zip(groups,QUESTIONS)):
  pool=signals([dict(id=str(d),text=docs[d],parent="",day=1.) for d in eligible],[dict(qid=str(j),q=q,day=2.,visible=[])],e)[0]
  rrf=rank_weighted_rrf(pool,**params["rrf"])
  base={int(c["id"]):float(np.array(cognitive_feature_vector_v2(c,c["score"]))@np.array(params["weights"])) for c in rrf}
  assert set(base)<=set(eligible) and len(base)>=5
  order=sorted(base,key=lambda d:(-base[d],d));rank={d:i for i,d in enumerate(order)}
  h=cue(q,cs);s={c:float(scores[i,1])+.25*("explicit_replacement" in h[c])-.25*("explicit_rejected_alternative" in h[c])-.25*("location_value_option" in h[c]) for c,i in zip(cs,ix)}
  anchors=sorted(cs,key=lambda c:-s[c])[:2]
  # Equal budget of 4 docs, freeze R1 top2. Extra candidates ranked by R1
  # reciprocal rank plus weak anchor evidence; no unique identity commitment.
  support={};pathsupport={};reasons={}
  for n,c in enumerate(anchors):
   aw=1. if n==0 else .7
   for cid,d,pol in outgoing[c]:
    support[d]=max(support.get(d,0),aw)
    reasons.setdefault(d,[]).append(["anchor",c])
    if pol!=1:continue
    for src,dst in links:
     if src!=cid:continue
     a1,b1=claims[src],claims[dst]
     if a1[2]!=b1[0] or b1[4]!=1:continue
     # Require the first document in initial semantic seeds to avoid arbitrary
     # propagation from every candidate; both endpoints are reviewed.
     if d not in order[:2]:continue
     dest=b1[3];pathsupport[dest]=max(pathsupport.get(dest,0),aw)
     reasons.setdefault(dest,[]).append(["reviewed_path",d,dest])
  # Fixed weights; candidate scores never veto R1. No gold or labels here.
  def blend(graph):
   tail=(set(order[2:])|set(support)|(set(pathsupport) if graph else set()))-set(order[:2]);assert tail<=set(eligible)
   return order[:2]+sorted(tail,key=lambda d:(-((1/(rank[d]+1) if d in rank else 0)+.18*support.get(d,0)+(.45*pathsupport.get(d,0) if graph else 0)),d))
  # Same frozen intent head, registry-based masking, no gold in inference.
  masked=q
  for c in sorted(cs,key=len,reverse=True):masked=masked.replace(c,"")
  ip=probs(encode(e,[masked]),iw)[0];intent=il[int(ip.argmax())]
  if float(ip.max())<ic:intent="other"
  # Narrow positive two-hop contract; other operations remain unverified.
  if any(x in q for x in ("不","是不是","吗","还是","谁")):intent="other"
  pairs,state=compatibility(q,cs,claims,links,anchors,intent)
  compatible={d for pair in pairs for d in pair}
  guarded=order[:2]+sorted((set(order[2:])|compatible)-set(order[:2]),key=lambda d:(-((1/(rank[d]+1) if d in rank else 0)+.45*(d in compatible)),d))
  path_only=sorted(compatible,key=lambda d:(rank.get(d,999),d)) if state=="resolved" else []
  rows.append(dict(query=q,gold=gold,forbidden=bad,anchors=anchors,R1=order,anchor=blend(False),hybrid=blend(True),guarded=guarded,path_only=path_only,intent=intent,state=state,pairs=pairs,path_docs=sorted(pathsupport),reasons=reasons))
 report=dict(n=len(rows),documents=len(DOCS),eligible=len(eligible),reviewed_claims=len(claims),prebuilt_links=len(links),metrics={k:{str(n):measure(rows,k,n) for n in (2,4,5)} for k in ("R1","anchor","hybrid","guarded","path_only")},states={s:sum(x["state"]==s for x in rows) for s in ("resolved","partial","missing","unsupported","conflict")},graph_active=sum(bool(x["path_docs"]) for x in rows),seconds=time.monotonic()-start,rows=rows)
 (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps({k:v for k,v in report.items() if k!="rows"},ensure_ascii=False))
 for x in rows:
  if x["state"]!="resolved" or set(x["path_only"][:4])!=set(x["gold"]):
   print(json.dumps({k:x[k] if k not in ("R1","anchor","hybrid") else x[k][:4] for k in ("query","gold","forbidden","anchors","R1","intent","state","path_only","pairs")},ensure_ascii=False))
 g.close()
if __name__=="__main__":main()

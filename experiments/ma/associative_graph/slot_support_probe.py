"""Natural query -> proposed plan -> source-bound bundle + R1 fallback.
No candidate plan is treated as verified. Synthetic reviewed annotations.
"""
import argparse,hashlib,json,re,time
from pathlib import Path
from datetime import date
import numpy as np
from graph import Graph,key
from ingest import Pipeline
from source_annotation import Source,AnnotationStore
from identity_bridge import IdentityBridge
from evidence_bundle import EvidenceBundle
from alias_resolver import AliasResolver
from role_operation_probe import mentions,Index
from target_context_probe import cue
from token_role_probe import features
from intent_probe import probs,encode
from rebuild.ma_runtime.encoder import BGESmallZhEmbedder
from rebuild.ma_runtime.retrieval import signals,rank_weighted_rrf,cognitive_feature_vector_v2
from rebuild.ma_runtime.ranker import PARAMETERS
from tokenizers import Tokenizer
from slot_support_cases import DOCS,ENTITIES,QUESTIONS
O="fixture";W="real"
def build(path):
 g=Graph(path);s=AnnotationStore(Pipeline(g,Index()));b=IdentityBridge(s);r=AliasResolver(b);eb=EvidenceBundle(b)
 for n in ENTITIES:
  if n!="小林":b.register(O,W,n,n)
 for ident in ("he-a","he-b"):b.register(O,W,ident,"小林")
 dm={}
 for i,(body,sub,pred,obj,pol,mode,accept,sid,interval) in enumerate(DOCS):
  src=Source(O,"fixture:"+str(i),"user",mode,body);s.ingest_source(src);dm[src.doc]=i
  if not accept:continue
  payload={"spans":[{"segment":0,"nature":"real","score":1.}],"claims":[{"segment":0,"evidence":body,"subject_role":"mentioned","subject":sub,"predicate":pred,"object":obj,"polarity":pol,"nature":"real","score":1.}]}
  s.apply(src,"fixture",0,payload)
  cid=b.review(O,src.doc,"fixture",key(s.relations(O,src.doc)[0]),sid or sub,obj,"review:"+str(i))
  if interval:eb.set_interval(O,W,cid,*interval,"interval:"+str(i))
 return g,b,eb,dm
def plan(q,ms,head_intent):
 # A deliberately narrow, deterministic plan proposal. No graph-success-based subject selection.
 if re.search("多少钱|价格|多少个|几件|一样吗|比较|谁更",q):return None,"unsupported"
 if not ms:return None,"unknown_subject"
 # Multiple explicit dates or unsupported relative dates must not be guessed.
 dates=re.findall(r"\d{4}-\d{2}-\d{2}",q)
 if len(dates)>1 or re.search("去年|今年|昨天|以前|过去|去年|前年",q):return None,"unsupported"
 try:asof=date.fromisoformat(dates[0]).isoformat() if dates else None
 except ValueError:return None,"unsupported"
 subject=ms[0][3]
 if len(subject)!=1:return None,"ambiguous_subject"
 if re.search("谁|哪个人|有人",q):return None,"unknown_subject"
 tail=q[ms[0][1]:]
 cat=bool(re.search("类别|哪[一]?类|种类|类型|品类|哪种",tail))
 loc=bool(re.search("哪儿|哪里|何处|哪个城区|哪个区域|在哪|位于",tail))
 # Explicit lexical cues override frozen intent proposal. No bare '不'
 # trigger: interrogative '喜不喜欢' retains positive question polarity.
 pol=-1 if re.search("不喜欢的|不爱吃的|不喝的|没有的|不拥有的",tail) else 1
 if re.search("出生",tail):first="birthplace"
 elif re.search("喜欢|偏爱|爱喝|爱吃|爱去|喜不喜欢",tail):first="likes"
 elif re.search("拥有|持有|手上|手里|名下|没有的",tail):first="owns"
 elif cat or loc:
  first=head_intent.split("/")[0] if "/" in head_intent else None
  if len(ms)>1 and "的" in tail and first is None:first="owns"
 else:first=None
 second="category" if cat else "located_in" if loc else None
 # A direct location question with one named entity and no relational cue.
 if loc and len(ms)==1 and not re.search("出生|喜欢|偏爱|爱去|拥有|手上|手里|的",tail):
  first="located_in";second=None
 elif first=="birthplace" and not re.search("地方|城市|城区|区域|位于",tail):second=None
 if first is None:return None,"unsupported"
 # More than one additional explicit mention is not a supported object constraint.
 if len(ms)>2 or len(ms)==2 and len(ms[1][3])!=1:return None,"unsupported"
 obj=ms[1][3][0] if len(ms)==2 else None
 return dict(owner=O,world=W,subjects=subject,r1=first,r2=second,object_=obj,polarity=pol,asof=asof),"proposed"
def metric(rows,k):
 gold=sum(len(x["gold"]) for x in rows);ret=sum(len(x[k]) for x in rows);hit=sum(len(set(x[k])&set(x["gold"])) for x in rows)
 return dict(gold=gold,returned=ret,matched=hit,recall=hit/gold,precision=hit/max(ret,1),complete=sum(bool(x["gold"]) and set(x["gold"])<=set(x[k]) for x in rows),forbidden=sum(len(set(x[k])&set(x["bad"])) for x in rows),unknown_forbidden=sum(not x["gold"] and bool(set(x[k])&set(x["bad"])) for x in rows))
def build_raw_candidates(g,eligible,docs):
 # Precompute tentative raw edges independently of query. Never populate
 # identity_claims or identity_links. Exact finite grammar, not semantic truth.
 g.db.execute("CREATE TABLE raw_bridge_candidates(owner TEXT,world TEXT,doc INT,subject TEXT,relation TEXT,object TEXT,polarity INT,PRIMARY KEY(owner,world,doc))")
 for d in eligible:
  if DOCS[d][6]:continue
  body=docs[d];ms=mentions(g.db,O,W,body)
  if len(ms)!=2 or any(len(m[3])!=1 for m in ms) or ms[0][0]!=0:continue
  a,b=ms
  middle=body[a[1]:b[0]];suffix=body[b[1]:]
  if not re.fullmatch(r"[。！!？? ]*",suffix):continue
  rel=None;pol=1
  if re.fullmatch(r"(?:最近|现在|一直)?(?:也|很|特别|更)?(?:喜欢|爱吃|爱喝|爱去)",middle):rel="likes"
  elif re.fullmatch(r"(?:最近|现在)?(?:不喜欢|不爱吃|不爱喝)",middle):rel="likes";pol=-1
  elif re.fullmatch(r"(?:新|刚|最近|上周)?(?:又|也)?(?:拥有|买了|买了一(?:台|件|个|把|支|架)|有一(?:台|件|个|把|支|架))",middle):rel="owns"
  elif re.fullmatch(r"(?:没有|不拥有)",middle):rel="owns";pol=-1
  if rel:g.db.execute("INSERT INTO raw_bridge_candidates VALUES(?,?,?,?,?,?,?)",(O,W,d,a[3][0],rel,b[3][0],pol))
 g.db.commit()
 return [tuple(row) for row in g.db.execute("SELECT doc,subject,relation,object,polarity FROM raw_bridge_candidates WHERE owner=? AND world=?",(O,W))]

# Request slots and source support are conservative lexical proposals,
# not extracted facts or a proof of entailment. Unknown slots retain baseline.
SLOTS=[
 ("serial",r"序列号|车架编号|编号",r"(?:序列号|车架编号|编号)(?:为|是|：|:)\s*[A-Za-z0-9-]{3,}"),
 ("model",r"型号",r"型号(?:为|是|：|:)\s*[A-Za-z0-9-]{2,}"),
 ("brand",r"品牌|牌子",r"(?:品牌|牌子)(?:为|是|：|:)\s*[^，。？?]{1,20}"),
 ("payment",r"付钱|付款|支付方式|怎么支付",r"(?:微信|支付宝|现金|银行卡|信用卡|刷卡|转账)(?:支付|付款|付钱|结账)?"),
 ("money",r"多少钱|多少元|价格|车费",r"(?:\d+(?:\.\d+)?|[零一二三四五六七八九十百千万两]+)\s*(?:元|块钱|人民币|美元)"),
 ("station",r"哪个地铁站|哪[一]?站|哪站下",r"(?:在|从)[^，。！？?]{1,15}站(?:下车|出站)"),
 ("line",r"哪条地铁线|几号线|哪[一]?条线路",r"(?:地铁|轨道交通)?\s*(?:\d+|[一二三四五六七八九十]+)号线"),
 ("color",r"颜色|什么色",r"(?:红|橙|黄|绿|青|蓝|紫|黑|白|灰|银|粉|棕|米|褐)色"),
 ("reason",r"为什么|什么原因|为何",r"因为[^，。！？?]{2,60}|原因(?:是|为)[^，。！？?]{2,60}|由于[^，。！？?]{2,60}"),
 ("giver",r"谁送的|谁给的|谁赠送",r"(?:是|由)[^，。！？?]{1,15}(?:送|赠送|给)的"),
 ("street",r"哪条街|哪[一]?条路",r"在[^，。！？?]{1,20}(?:路|街|巷|大道)(?:上|旁|号|，|。)"),
 ("shop",r"哪家(?:咖啡店|店|商店|餐厅)|在哪里买",r"(?:在|从)[^，。！？?]{1,20}(?:咖啡馆|咖啡店|商店|店|超市|商城|市场)(?:买|购|订)"),
 ("clock",r"几点|什么时刻",r"(?:\d{1,2}|[一二三四五六七八九十两]+)点(?:\d{1,2}分|半)?|\d{1,2}:\d{2}"),
 ("date",r"哪一天|哪天|什么日期",r"(?:\d{4}年)?\d{1,2}月\d{1,2}[日号]|\d{4}-\d{2}-\d{2}"),
 ("duration",r"多长时间|多久|耗时",r"(?:\d+(?:\.\d+)?|[一二三四五六七八九十两]+)\s*(?:分钟|小时|秒钟)"),
 ("count",r"有几个|有多少个|多少件",r"(?:\d+|[一二三四五六七八九十两]+)(?:个|件|台|把|支)"),
 ("storage",r"停在哪里|放在哪里|存放在哪",r"(?:放在|停在|存放在)[^，。！？?]{1,30}"),
]
def request_slots(q):
 return [(name,a) for name,p,a in SLOTS if re.search(p,q)]
def supports(q,body,slots):
 # Refuse question/explicit uncertainty as positive support; no promotion.
 if re.search(r"不知道|不清楚|未记录|未登记|猜测|可能|据说|传闻|[？?]",body):return False
 return all(re.search(a,body) for _,a in slots)

def main():
 p=argparse.ArgumentParser();p.add_argument("--out",required=True);a=p.parse_args();out=Path(a.out);out.mkdir(exist_ok=False)
 g,b,eb,dm=build(out/"graph.db");eligible=[i for i,d in enumerate(DOCS) if d[5]=="real"];docs=[d[0] for d in DOCS];params=json.loads(PARAMETERS.read_text())
 def load(path,sha):
  assert hashlib.sha256(Path(path).read_bytes()).hexdigest()==sha
  return np.load(path,allow_pickle=False)
 with load("token-role-v1/heads.npz","19bd01e79889b18ed8456ec41c46088143d22398e896c8d53382b8199cfdf5cb") as z:w=z["span"]
 with load("intent-probe-v1/intent.npz","f5b3983bba06a3032ce979d2ef61df49d17428049acf14e0c2136ef8771052b0") as z:iw=z["weights"];il=list(z["labels"]);ic=float(z["cut"])
 root=Path("/opt/synora-ma-bge-35bd35a");e=BGESmallZhEmbedder(str(root))
 matches=[p for p in root.glob("**/*.json") if p.stat().st_size<10000000 and hashlib.sha256(p.read_bytes()).hexdigest()=="48cea5d44424912a6fd1ea647bf4fe50b55ab8b1e5879c3275f80e339e8fae26"];assert len(matches)==1
 tok=Tokenizer.from_file(str(matches[0]));start=time.monotonic()
 msall=[mentions(g.db,O,W,q) for q,_,_,_ in QUESTIONS]
 cases=[(q,list(dict.fromkeys(m[2] for m in ms)),[]) for (q,_,_,_),ms in zip(QUESTIONS,msall)]
 xx,_,groups=features(e,tok,cases);scores=probs(xx[1],w)
 claims={x[0]:(x[1],x[2],x[3],dm[x[4]],x[5]) for x in g.db.execute("SELECT id,subject,predicate,object,doc,polarity FROM identity_claims WHERE owner=? AND world=? AND status='accepted'",(O,W))}
 links=list(g.db.execute("SELECT src,dst FROM identity_links WHERE owner=? AND world=?",(O,W)));rows=[]
 raw_candidates=build_raw_candidates(g,eligible,docs)
 assert len(claims)==g.db.execute("SELECT count(*) FROM identity_claims WHERE owner=? AND world=?",(O,W)).fetchone()[0]
 for j,((q,cs,_,ix),(_,expected,gold,bad),ms) in enumerate(zip(groups,QUESTIONS,msall)):
  pool=signals([dict(id=str(d),text=docs[d],parent="",day=1.) for d in eligible],[dict(qid=str(j),q=q,day=2.,visible=[])],e)[0]
  base={int(c["id"]):float(np.array(cognitive_feature_vector_v2(c,c["score"]))@np.array(params["weights"])) for c in rank_weighted_rrf(pool,**params["rrf"])}
  order=sorted(base,key=lambda d:(-base[d],d));rank={d:i for i,d in enumerate(order)};assert len(order)>=4 and set(order)<=set(eligible)
  h=cue(q,cs);s={c:float(scores[i,1])+.25*("explicit_replacement" in h[c])-.25*("explicit_rejected_alternative" in h[c])-.25*("location_value_option" in h[c]) for c,i in zip(cs,ix)}
  anchors=sorted(cs,key=lambda c:-s[c])[:2];support={};ps={}
  for n,label in enumerate(anchors):
   aw=1. if n==0 else .7;ids={i for m in ms if m[2]==label for i in m[3]}
   for cid,c in claims.items():
    if c[0] not in ids:continue
    d=c[3];support[d]=max(support.get(d,0),aw)
    if c[4]!=1 or d not in order[:2]:continue
    for x,y in links:
     if x==cid and claims[y][0]==c[2] and claims[y][4]==1:
      dest=claims[y][3];ps[dest]=max(ps.get(dest,0),aw)
  tail=(set(order[2:])|set(support)|set(ps))-set(order[:2])
  hybrid=order[:2]+sorted(tail,key=lambda d:(-((1/(rank[d]+1) if d in rank else 0)+.18*support.get(d,0)+.45*ps.get(d,0)),d))
  masked=q
  for c in sorted(cs,key=len,reverse=True):masked=masked.replace(c,"")
  ip=probs(encode(e,[masked]),iw)[0];intent=il[int(ip.argmax())] if float(ip.max())>=ic else "other"
  proposed,state=plan(q,ms,intent)
  bundle=eb.read(**proposed) if proposed else dict(state=state,evidence=[],paths=[],missing=[],query_plan_verified=False)
  ids=list(dict.fromkeys(dm[x["doc"]] for x in bundle["evidence"]));assert set(ids)<=set(eligible) and not bundle["query_plan_verified"]
  # Same 4-document budget. Prioritize bundle evidence, fill with hybrid fallback.
  # Preserve source/status labels; fallback never marked reviewed by the plan.
  chosen=(ids+ [d for d in hybrid if d not in ids])[:4]
  # Fixed policies declared before observing evaluation scores.
  # Early stop is deliberately tested as an ablation, not trusted as proof
  # that an annotation graph covers all original sources.
  state=bundle["state"];terminal=state in ("complete","conflict","opposite_premise","time_unspecified")
  stop=ids[:4] if terminal and ids else chosen
  # Raw-coverage guard: retain matching unreviewed original text candidates.
  # Compare dense cosine to the best candidate; threshold fixed in advance.
  dense={int(x["id"]):float(x["bge_dense"]) for x in pool["candidates"]}
  best=max(dense.values(),default=0.)
  anchor_text=ms[0][2] if ms else ""
  raw=[d for d in order[:8] if not DOCS[d][6] and d not in ids and anchor_text and anchor_text in docs[d] and dense.get(d,-1)>=max(.45,best-.08)]
  raw=raw[:2]
  # Do not fill all slots when there is useful reviewed evidence. For missing
  # or unsupported routes keep top two semantic candidates, with up to two
  # additional near-best semantic candidates. Ambiguity remains unconfirmed.
  near=[d for d in order[:4] if dense.get(d,-1)>=max(.45,best-.08)]
  if ids:
   adaptive=(ids+raw)[:4]
  else:
   adaptive=list(dict.fromkeys(order[:2]+near))[:4]
  # Extend only a proposed, unambiguous relation plan. No automatic fact
  # promotion: both raw assertion and its joined path remain candidates.
  pairs=[];raw_opposite=[]
  if proposed and len(proposed["subjects"])==1 and state not in ("conflict","ambiguous_subject","time_unspecified","opposite_premise"):
   subject=proposed["subjects"][0];p1=proposed["r1"];p2=proposed["r2"];obj=proposed["object_"];pol=proposed["polarity"]
   for d,a,p,b,v in raw_candidates:
    if a!=subject or p!=p1 or (obj is not None and obj!=b):continue
    if v!=pol:
     if obj is not None:raw_opposite.append(d)
     continue
    if proposed["asof"] is not None:continue # raw dates unknown
    if not p2:
     pairs.append([d]);continue
    seconds=[c for c in claims.values() if c[0]==b and c[1]==p2 and c[4]==1 and DOCS[c[3]][8] is None]
    for c in seconds:
     if not any(z[0]==b and z[1]==p2 and z[2]==c[2] and z[4]==-1 for z in claims.values()):pairs.append([d,c[3]])
  # Prefer a whole tentative path, not a lone raw assertion. Preserve reviewed
  # bundle before alternatives. An opposite premise never grows positive path.
  expanded=list(ids[:4]);new_paths=[]
  for p in pairs:
   add=[d for d in p if d not in expanded]
   if len(expanded)+len(add)<=4:
    expanded.extend(add);new_paths.append(p)
  for d in raw_opposite:
   if len(expanded)<4 and d not in expanded:expanded.append(d)
  for d in adaptive:
   if len(expanded)<4 and d not in expanded:expanded.append(d)
  # When the raw scan finds unreviewed relation candidates, coverage remains
  # unresolved even if the reviewed subgraph is structurally complete.
  # Frozen thresholds, no tuning on these cases. Test score-only versus
  # score+margin against a conservative structural gate. Reviewed and raw
  # path candidates are preserved; never claim semantic sufficiency.
  protected=list(dict.fromkeys(ids+[d for pair in new_paths for d in pair]+raw_opposite))[:4]
  rest=[d for d in expanded if d not in protected]
  dense_sorted=sorted(dense.values(),reverse=True)
  margin=dense_sorted[0]-dense_sorted[1] if len(dense_sorted)>1 else 0.
  # Candidate-wise absolute and relative dense evidence.
  score_gate=(protected+[d for d in rest if dense.get(d,-1)>=max(.60,best-.08)])[:4]
  # A strong semantic signal is not a sufficient answer, so treat this as
  # an abstention hypothesis only. For no-path questions require a dominant
  # candidate, not just a high topical match.
  margin_gate=score_gate if protected or (best>=.60 and margin>=.025) else []
  # Preserve raw-only fallback if strong; graph ambiguity must not select one
  # homonym. A missing structured premise is not proof of absence, so expose
  # raw candidates only when source contains all explicit query entities.
  scoped=[]
  for d in rest:
   if state in ("ambiguous_subject","unknown_subject"):continue
   if state=="missing" and (not cs or not all(c in docs[d] for c in cs)):continue
   if dense.get(d,-1)>=max(.60,best-.08):scoped.append(d)
  structural=(protected+scoped)[:4]
  # Compare all policies with gold only in metric() below.
  slots=request_slots(q)
  # Existing slot features as a hard filter (ablation); the original R1
  # weights already use these features softly. No tuning of baseline.
  feats={int(x["id"]):x for x in pool["candidates"]}
  legacy=(protected+[d for d in scoped if feats[d]["slot_miss"]==0 and feats[d]["scalar_unmet"]==0])[:4]
  # New support-aware fallback only for recognized attribute requests.
  # Allow R1 top8 to replenish after filtering. Preserve graph evidence
  # for ordinary relation queries; slot-specific requests do not certify
  # an unrelated graph path. All emitted items remain candidate source evidence.
  slot_selected=structural
  if slots:
   cand=[d for d in order[:8] if (not cs or all(c in docs[d] for c in cs)) and dense.get(d,-1)>=max(.60,best-.08) and supports(q,docs[d],slots)]
   slot_selected=cand[:4] if state not in ("ambiguous_subject","unknown_subject") else []
  rows.append(dict(slot_legacy=legacy,slot_support=slot_selected,requested_slots=[s for s,_ in slots],score_gate=score_gate,margin_gate=margin_gate,structural=structural,protected=protected,best_dense=best,dense_margin=margin,query=q,expected=expected,state=state,gold=gold,bad=bad,R1=order[:4],hybrid=hybrid[:4],bundle_only=ids[:4],combined=chosen,stop=stop,adaptive=adaptive,expanded=expanded,raw_guard=raw,raw_pairs=new_paths,raw_opposite=raw_opposite,coverage_verified=False,plan=proposed,proposed_intent=intent,bundle=bundle,fallback=[d for d in expanded if d not in ids]))
 report=dict(n=len(rows),documents=len(DOCS),eligible=len(eligible),claims=len(claims),links=len(links),metrics={k:metric(rows,k) for k in ("R1","hybrid","bundle_only","combined","stop","adaptive","expanded","score_gate","margin_gate","structural","slot_legacy","slot_support")},slot_queries=sum(bool(x["requested_slots"]) for x in rows),raw_candidates=raw_candidates,expanded_active=sum(bool(x["raw_pairs"] or x["raw_opposite"]) for x in rows),state_correct=sum(x["state"]==x["expected"] for x in rows),bundle_exact=sum(set(x["bundle_only"])==set(x["gold"]) for x in rows),false_complete=sum(x["state"]=="complete" and (x["expected"]!="complete" or set(x["bundle_only"])!=set(x["gold"])) for x in rows),states={s:sum(x["state"]==s for x in rows) for s in sorted({x["state"] for x in rows})},seconds=time.monotonic()-start,rows=rows)
 (out/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps({k:v for k,v in report.items() if k!="rows"},ensure_ascii=False))
 for x in rows:
  if not x["gold"] or set(x["gold"])-set(x["slot_support"]):print(json.dumps({k:x[k] for k in ("query","expected","state","gold","structural","slot_legacy","slot_support","requested_slots","best_dense")},ensure_ascii=False))
 g.close()
if __name__=="__main__":main()

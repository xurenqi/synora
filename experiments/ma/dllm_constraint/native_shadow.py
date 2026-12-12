"""Native MA/M2 candidate shadow scoring, fresh raw queries, no answer extraction.
The only labels used by evaluation are exact source refs. No labels enter scoring.
No production edits, training, external model calls, or real conversations.
"""
import os,sys,time,json,statistics as st,resource,subprocess,math
from pathlib import Path
from collections import Counter
from functools import lru_cache
import numpy as np
import onnxruntime as ort
from transformers import AutoTokenizer
from .probe import download,sha,REV
from rebuild import ma_unified
from rebuild.ma_runtime import lexical_adapter as la
from rebuild.ma_runtime.encoder import BGESmallZhEmbedder

# Two distinct episodes per group, each three history turns, with two
# independently authored questions and a cross-episode/no-answer distractor.
# Each tuple contains episodes, then (raw question, target episode, target row).
CASES=[
([["阿栀陪我去看了一场手工展。","展览结束后我们到花店挑礼物。","阿栀最后选了一盆白色风信子。"],["阿禾陪我去书店。","她在那里买了新的书签。","她说喜欢木质书签。"]],[("还记得陪我看手工展的人最后选了什么礼物吗？",0,2),("阿禾喜欢哪种书签？",1,2),("阿栀买的木质书签是什么颜色？",-1,-1)]),
([["我在做轻舟项目的备份工具。","先写了一个 CSV 版本，后来弃用。","最终备份清单采用 TOML。"],["我维护雾灯项目的仪表盘。","仪表盘读的是 CSV 数据。","日志保留期限为十五天。"]],[("轻舟备份工具最后用了哪种清单格式？",0,2),("雾灯项目日志留多少天？",1,2),("轻舟备份日志保留了多少天？",-1,-1)]),
([["星期二预约了修相机。","维修师说缺一件配件，只能改期。","后来改为周日下午。"],["星期二去配眼镜。","镜片提前到货了。","店员叫我周四上午去取。"]],[("相机维修最终约在什么时候？",0,2),("什么时候去取新眼镜？",1,2),("周四取相机的地点是什么？",-1,-1)]),
([["我把旧键盘借给了小北。","他发现空格键松了。","小北说下月五号还我。"],["小西借给我一个鼠标。","鼠标的滚轮有点紧。","我准备周末还给小西。"]],[("借走我键盘的人说什么时候归还？",0,2),("谁借给了我鼠标？",1,0),("小西说什么时候还我的旧键盘？",-1,-1)]),
([["开始写科幻短篇《盐星》。","故事里的主角搬到一座浮岛。","那座浮岛叫苍羽港。"],["现实中计划去海边旅行。","我订了两晚青潮民宿。","车票还没买。"]],[("盐星里主角后来住在哪座浮岛？",0,2),("现实旅行订的住宿叫什么？",1,1),("苍羽港民宿的车票是什么时候买的？",-1,-1)]),
([["今天研究鹤川服务的端口。","原来是 9142，和调试工具冲突。","已经把鹤川服务迁到 9412。"],["青禾服务做了压力测试。","仍然在 9142 上监听。","压测结束后关闭了测试开关。"]],[("鹤川服务当前用什么端口？",0,2),("青禾压测后关掉了什么？",1,2),("鹤川服务压力测试跑了多久？",-1,-1)]),
([["给阳台种植架装了滴灌装置。","发现喷水头附近漏水。","最后换掉了硅胶垫圈。"],["鱼缸过滤器出了故障。","发现进水软管老化。","更换后剩余软管放在玻璃柜里。"]],[("滴灌装置漏水最后更换了什么？",0,2),("鱼缸剩余的软管放在哪里？",1,2),("滴灌的剩余硅胶垫圈放在哪里？",-1,-1)]),
([["我想报名一家陶艺工作室。","本来想学拉坯，不过时间冲突。","最后报名的是手捏陶。"],["同事在另一家工作室上课。","他选了拉坯课程。","每周三晚上去上课。"]],[("我最后选的陶艺课程叫什么？",0,2),("同事什么时候去学陶艺？",1,2),("我的拉坯课每周三几点开始？",-1,-1)]),
([["去外婆家翻出了两本老相册。","其中一本记录的是春天旅行。","春天那本收进书柜左边第二层。"],["舅舅拿来一盒旧胶卷。","是冬季山间拍的照片。","胶卷放在柜子的右侧抽屉。"]],[("外婆家找到的春天旅行相册放哪儿了？",0,2),("舅舅的胶卷记录了什么季节？",1,1),("冬季山间的春天旅行相册放哪里？",-1,-1)]),
([["我帮阿芙调试游戏手柄。","一开始怀疑蓝牙断连。","实际测出摇杆电位器接触不良。"],["给弟弟修无线耳机。","这次确实是蓝牙模块故障。","配件需要下周才到。"]],[("阿芙的手柄最后查出来是什么故障？",0,2),("弟弟的耳机配件何时到？",1,2),("阿芙手柄的蓝牙配件哪天到？",-1,-1)]),
([["白石画室委托我整理作品。","作品按作者和日期归档。","最后使用的标签前缀是 AR-W。"],["白石摄影社委托我整理照片。","照片按地点和主题归档。","标签前缀是 AR-P。"]],[("白石画室作品归档的标签前缀是什么？",0,2),("摄影社照片按哪些字段归档？",1,1),("白石画室的地点标签颜色是什么？",-1,-1)]),
([["这周考虑给表妹买一份礼物。","她明确说不要香薰。","她想要一本天文图鉴。"],["给朋友挑乔迁礼物。","朋友喜欢木质香薰。","我已买好放在玄关。"]],[("表妹想收到什么？",0,2),("朋友的乔迁礼物放哪儿？",1,2),("给表妹买好的香薰放在哪儿？",-1,-1)]),
([["之前给星澜程序加了一项导出功能。","旧版 5.2.1 会漏掉日期。","已决定弃用 5.2.1 并保留 5.2.2。"],["月谷程序新增导入功能。","月谷当前版本是 5.2.1。","导入只支持 TSV 格式。"]],[("星澜保留哪个修复版本？",0,2),("月谷导入支持什么格式？",1,2),("星澜的 TSV 导入版本是什么？",-1,-1)]),
([["我在车站捡到一个灰色布袋。","工作人员说要移交失物招领处。","我把它交给了值班员陈姐。"],["朋友在咖啡馆忘了一把伞。","服务员帮他收起来。","第二天朋友去取回了伞。"]],[("车站捡到的布袋最终交给谁了？",0,2),("朋友的伞什么时候取回？",1,2),("咖啡馆灰色布袋被谁取走了？",-1,-1)]),
([["我和岚音合作做播客片头。","岚音负责配乐，我负责剪辑。","片头音频最后存成 FLAC。"],["清野帮我整理会议录音。","清野只做文字转录。","音频原始文件是 WAV。"]],[("播客片头的最终音频格式是什么？",0,2),("清野负责录音的哪项工作？",1,1),("岚音把会议录音转录成了什么文件？",-1,-1)]),
([["Mira helped me restore an old radio.","The first repair failed because the connector was loose.","We finally replaced the socket."],["Nolan repaired a desk fan.","He replaced a cracked cable.","The spare cable is in a silver box."]],[("What did we finally replace in the radio Mira helped with?",0,2),("Where is Nolan's spare cable?",1,2),("Where is the spare socket Nolan bought for the radio?",-1,-1)]),
]
def main(cases=CASES,output='dllm-native-result.json',contrast=False,bias_probe=False,group_limit=None):
 os.environ["SYNORA_MA_TOKENIZER"]="lexical";os.environ["SYNORA_MA_M2_MODE"]="review"
 root=Path(os.environ["RUNNER_TEMP"])/"dllm";manifest=download(root)
 tok=AutoTokenizer.from_pretrained(root,trust_remote_code=False,local_files_only=True)
 mask=tok.mask_token_id;assert mask is not None and tok.is_fast
 src=root/"onnx/model_quantized.onnx";patched=root/"onnx/model_cpu_compatible.onnx"
 subprocess.run([sys.executable,"-m","experiments.ma.dllm_constraint.lower_conv",str(src),str(patched)],check=True)
 opts=ort.SessionOptions();opts.intra_op_num_threads=2;opts.inter_op_num_threads=1
 sess=ort.InferenceSession(str(patched),sess_options=opts,providers=["CPUExecutionProvider"])
 bge=BGESmallZhEmbedder(os.environ["SYNORA_MA_MODEL_CACHE"])
 def enc(s):return tok.encode(s,add_special_tokens=False)
 def select(text,terms,df,n,avoid=""):
  z=tok(text,add_special_tokens=False,return_offsets_mapping=True)
  ids=z["input_ids"];offsets=z["offset_mapping"];spans=[]
  for term in terms:
   # Fixed rarity priority, no gold or answer-slot extraction.
   a=text.casefold().find(term.casefold())
   if a<0:continue
   b=a+len(term);inds=[i for i,(u,v) in enumerate(offsets) if u<b and a<v]
   if not inds or len(inds)>6:continue
   weight=math.log((n+1)/(df.get(term,0)+.5))
   spans.append((term.casefold() in avoid.casefold(),-weight,-len(term),a,inds,term))
  selected=set();chosen=[]
  for _,_,_,_,ii,t in sorted(spans):
   if selected.intersection(ii) or len(selected)+len(ii)>min(8,max(1,len(ids)//2)):continue
   selected.update(ii);chosen.append(t)
   if len(chosen)==2:break
  return ids,sorted(selected),chosen
 @lru_cache(maxsize=2048)
 def masked(prefix,ids,positions):
  if not positions:return None
  pre=enc(prefix);seq=list(ids);target=[seq[i] for i in positions]
  for i in positions:seq[i]=mask
  x=np.asarray([pre+seq],dtype=np.int64);assert x.shape[1]<=256
  logits=sess.run(["logits"],{"input_ids":x,"attention_mask":np.ones_like(x)})[0][0,[len(pre)+i for i in positions],:].astype(np.float64)
  logits-=logits.max(axis=-1,keepdims=True);logits-=np.log(np.exp(logits).sum(axis=-1,keepdims=True))
  val=float(logits[np.arange(len(target)),target].mean());assert math.isfinite(val)
  return val
 def masked_ids(prefix_ids,ids,positions,attention=None):
  pre=list(prefix_ids);seq=list(ids);target=[seq[i] for i in positions]
  for i in positions:seq[i]=mask
  x=np.asarray([pre+seq],dtype=np.int64);assert x.shape[1]<=256
  att=np.ones_like(x) if attention is None else np.asarray([list(attention)+[1]*len(seq)],dtype=np.int64)
  logits=sess.run(["logits"],{"input_ids":x,"attention_mask":att})[0][0,[len(pre)+i for i in positions],:].astype(np.float64)
  logits-=logits.max(axis=-1,keepdims=True);logits-=np.log(np.exp(logits).sum(axis=-1,keepdims=True))
  value=float(logits[np.arange(len(target)),target].mean());assert math.isfinite(value)
  return value
 def controlled(qids,qpos,path):
  import random
  heading="历史：\n";prefix=heading+path+"\n问题："
  z=tok(prefix,add_special_tokens=False,return_offsets_mapping=True)
  ids=z["input_ids"];start=len(heading);end=start+len(path)
  indices=[i for i,(a,b) in enumerate(z["offset_mapping"]) if a>=start and b<=end and b>a]
  assert len(indices)>=2 and qpos
  removed=ids.copy();attention=[1]*len(ids)
  for i in indices:removed[i]=mask;attention[i]=0
  actual=masked_ids(ids,qids,qpos);bare=masked("问题：",tuple(qids),tuple(qpos))
  noisy=masked_ids(removed,qids,qpos)
  hidden=masked_ids(removed,qids,qpos,attention)
  shuffled=[]
  for seed in (17,53,101):
   words=[ids[i] for i in indices];random.Random(seed).shuffle(words);alt=ids.copy()
   for i,w in zip(indices,words):alt[i]=w
   shuffled.append(masked_ids(alt,qids,qpos))
  neutral=[]
  for sym in ("。","的"):
   v=enc(sym);assert len(v)==1
   alt=ids.copy()
   for i in indices:alt[i]=v[0]
   neutral.append(masked_ids(alt,qids,qpos))
  return dict(position=len(ids),masked_tokens=len(qpos),body_tokens=len(indices),
     absolute=actual,bare=bare,original=actual-bare,
     mask_gain=actual-noisy,hidden_gain=actual-hidden,shuffle_gain=actual-st.mean(shuffled),
     filler_gain=actual-st.mean(neutral),controls=[noisy-bare,hidden-bare,st.mean(shuffled)-bare,st.mean(neutral)-bare])
 def diff(prefix,base,ids,pos):
  if not pos:return None
  return masked(prefix,tuple(ids),tuple(pos))-masked(base,tuple(ids),tuple(pos))
 records=[]
 for i,(episodes,queries) in enumerate(cases):
  if group_limit is not None and i>=group_limit:break
  rows=[];targets={}
  for k in (i,(i+1)%len(cases),(i+5)%len(cases),(i+9)%len(cases)):
   for ei,ep in enumerate(cases[k][0]):
    for j,txt in enumerate(ep):
     n=len(rows);ref=f"{n:032d}:user"
     rows.append(dict(id=ref,parent=f"{n-1:032d}:user" if j else "",day=20200+n/1440,text=txt))
     if k==i:targets[ei,j]=ref
  by={r["id"]:r for r in rows};m=la.model(rows);cues={r["id"]:la.cues(m,r["text"]) for r in rows}
  df=Counter(w for ws in cues.values() for w in set(ws))
  snap=(rows,set(),{},{});owner="dllm-native-synthetic-"+str(i)
  for j,(q,ei,ri) in enumerate(queries):
   target=targets.get((ei,ri))
   os.environ["SYNORA_MA_M2_MODE"]="off";p0=ma_unified.propose(snap,owner,f"q{j}",q,{"route":"B"},20201*86400,[])
   os.environ["SYNORA_MA_M2_MODE"]="review";p=ma_unified.propose(snap,owner,f"q{j}",q,{"route":"B"},20201*86400,[])
   old=p0["candidates"];pool=p["candidates"];assert pool[:len(old)]==old
   assert p0["diagnostics"].get("gate_accepted")==p["diagnostics"].get("gate_accepted")
   qids,qpos,qterms=select(q,la.cues(m,q),df,len(rows))
   qv=bge.encode([q],is_query=True)[0]
   rs=[]
   def ancestors(ref):
    result=[];ref=by[ref]["parent"]
    for _ in range(2):
     if ref not in by:break
     a=by[ref];result.insert(0,a);ref=a["parent"]
    return result
   for rank,c in enumerate(pool):
    r=by[c["ref"]];anc=[];ref=r["parent"]
    for _ in range(2):
     if ref not in by:break
     a=by[ref];anc.insert(0,a["text"]);ref=a["parent"]
    path="\n".join(anc+[r["text"]]);pre="历史：\n"+("\n".join(anc)+"\n" if anc else "")
    tids,tpos,tterms=select(r["text"],cues[r["id"]],df,len(rows),q)
    started=time.perf_counter()
    # The raw question is kept as a question; no handcrafted cloze.
    reverse=diff("历史：\n"+path+"\n问题：","问题：",qids,qpos)
    forward=diff("问题："+q+"\n"+pre,pre,tids,tpos)
    both=(reverse+forward)/2 if reverse is not None and forward is not None else None
    bges=float(bge.encode([path])[0]@qv)
    extra_scores={}
    if bias_probe:
     extra_scores=controlled(qids,qpos,path)
     assert abs(extra_scores['original']-reverse)<1e-6
    if contrast:
     # Actual information contributed by the endpoint, rather than the
     # accumulated topical familiarity of the whole historical prefix.
     hist=lambda parts:"历史：\n"+"\n".join(parts)+("\n" if parts else "")+"问题："
     inc=diff(hist(anc+[r["text"]]),hist(anc),qids,qpos)
     # A second control replaces only the ancestor context, holding both
     # question and candidate text fixed. Choose the nearest competing
     # parent chain from the retrieved pool; no target labels enter scoring.
     real_anc=ancestors(r["id"]);foil=None;interaction=None
     if real_anc:
      options=[]
      for other in pool:
       chain=ancestors(other["ref"])
       if len(chain)!=len(real_anc) or chain[0]["id"]==real_anc[0]["id"]:continue
       parts=[a["text"] for a in chain]
       similarity=float(bge.encode(["\n".join(parts)])[0]@qv)
       options.append((similarity,other["ref"],parts))
      if options:
       _,foil,parts=max(options,key=lambda x:(x[0],x[1]))
       alternate=diff(hist(parts+[r["text"]]),hist(parts),qids,qpos)
       if inc is not None and alternate is not None:
        interaction=inc-alternate
     extra_scores=dict(incremental=inc,incremental_both=(inc+forward)/2 if inc is not None and forward is not None else None,
                       interaction=interaction,foil=foil)
    rs.append(dict(ref=r["id"],text=r["text"],path=path,rank=rank,
      extra=c.get("retriever")=="M2",target=r["id"]==target,bge=bges,forward=forward,reverse=reverse,both=both,terms=tterms,ms=(time.perf_counter()-started)*1000,**extra_scores))
   records.append(dict(i=i,j=j,query=q,target=target,query_terms=qterms,state=p["diagnostics"].get("m2",{}).get("state","not_triggered"),rows=rs))
   print("NATIVE_CASE",i,j,"target",target,"pool",len(rs),"extra",sum(r["extra"] for r in rs),flush=True)
  masked.cache_clear()
 positives=[r for r in records if r["target"] is not None];negatives=[r for r in records if r["target"] is None]
 hits=[r for r in positives if any(c["target"] for c in r["rows"])]
 def best(rs,k):
  if not rs:return None
  return max(rs,key=lambda c:(float("-inf") if c[k] is None else c[k],-c["rank"]))
 methods={}
 for k in (("bge","forward","reverse","both","incremental","incremental_both","interaction") if contrast else ("bge","forward","reverse","both")):
  methods[k]={"top1":sum(bool(r["rows"]) and best(r["rows"],k)["target"] for r in positives),"pool_hit_top1":sum(best(r["rows"],k)["target"] for r in hits)}
  # Matched comparison inside actual candidate pool (non-target can still support answer).
  pairs=[(t,c) for r in hits for t in r["rows"] if t["target"] for c in r["rows"] if not c["target"] and t[k] is not None and c[k] is not None]
  methods[k].update(pairs=len(pairs),wins=sum(t[k]>c[k] for t,c in pairs))
  if contrast:
   available=[r for r in hits if any(c["target"] and c[k] is not None for c in r["rows"])]
   # Matched BGE baseline on the exact same valid comparison subset.
   methods[k].update(target_coverage=len(available),paired_bge_wins=sum(t["bge"]>c["bge"] for t,c in pairs))
   def carries(r,c):
    if r["target"] is None:return False
    t=int(r["target"].split(":")[0]);n=int(c["ref"].split(":")[0])
    return n//3==t//3 and t<=n
   path_pairs=[(t,c) for r in hits for t in r["rows"] if carries(r,t) for c in r["rows"] if not carries(r,c) and t[k] is not None and c[k] is not None]
   same=[(t,c) for t,c in path_pairs if int(t["ref"].split(":")[0])//3==int(c["ref"].split(":")[0])//3]
   methods[k].update(path_pairs=len(path_pairs),path_wins=sum(t[k]>c[k] for t,c in path_pairs),
                     path_bge_wins=sum(t["bge"]>c["bge"] for t,c in path_pairs),
                     same_episode_pairs=len(same),same_episode_wins=sum(t[k]>c[k] for t,c in same),
                     same_episode_bge_wins=sum(t["bge"]>c["bge"] for t,c in same))
 # Fixed zero/positive gain thresholds, no threshold optimization or deployment.
 # Unknown scores are retained to preserve existing behavior.
 thresholds=[]
 for x in (0.,.5,1.,2.):
  keep=lambda c:not c["extra"] or c["both"] is None or c["both"]>=x
  thresholds.append(dict(threshold=x,positive_recall=sum(any(c["target"] and keep(c) for c in r["rows"]) for r in positives),
    negative_extras=sum(c["extra"] and keep(c) for r in negatives for c in r["rows"]),
    all_extras=sum(c["extra"] and keep(c) for r in records for c in r["rows"])))
 summary=dict(queries=len(records),positives=len(positives),negatives=len(negatives),base_recall=sum(any(c["target"] and not c["extra"] for c in r["rows"]) for r in positives),m2_recall=len(hits),base_top1=sum(bool(r["rows"]) and r["rows"][0]["target"] for r in positives),extra_total=sum(c["extra"] for r in records for c in r["rows"]),negative_extra=sum(c["extra"] for r in negatives for c in r["rows"]),missing_score=sum(c["both"] is None for r in records for c in r["rows"]),methods=methods,thresholds=thresholds,mean_score_ms=st.mean(c["ms"] for r in records for c in r["rows"]),peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024)
 if bias_probe:
  all_rows=[c for r in records for c in r["rows"]]
  summary["controls"]={}
  for k in ("reverse","original","mask_gain","hidden_gain","shuffle_gain","filler_gain"):
   vals=[c[k] for c in all_rows]
   pairs=[(t,c) for r in hits for t in r["rows"] if t["target"] for c in r["rows"] if not c["target"]]
   summary["controls"][k]=dict(median=st.median(vals),pairs=len(pairs),wins=sum(t[k]>c[k] for t,c in pairs))
  summary["control_shift_medians"]=[st.median(c["controls"][i] for c in all_rows) for i in range(4)]
  summary["prefix_token_range"]=[min(c["position"] for c in all_rows),max(c["position"] for c in all_rows)]
  print("BIAS_METRICS",json.dumps(summary["controls"],ensure_ascii=False),json.dumps(summary["control_shift_medians"]),flush=True)
 Path(output).write_text(json.dumps(dict(summary=summary,records=records,manifest=manifest,model_hash=sha(patched)),ensure_ascii=False,indent=2))
 print("NATIVE_METRICS",json.dumps(summary,ensure_ascii=False),flush=True)
if __name__=="__main__":main()

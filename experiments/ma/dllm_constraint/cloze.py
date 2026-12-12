"""Native masked-span reconstruction probe, separate fresh cases.
Compare the same candidate with no history, supporting history and mismatched history.
No instruction classification, no user data, no fitted threshold.
"""
import os,time,json,statistics as st,resource,subprocess,sys
from pathlib import Path
import numpy as np
import onnxruntime as ort
from transformers import AutoTokenizer
from .probe import download,sha,REV
from rebuild.ma_runtime.encoder import BGESmallZhEmbedder

# language, relation cloze prefix, supported evidence, supported fill,
# misleading evidence, misleading fill. Both contexts can contain true facts.
CASES=[
("zh","小遥最常点的饮料是","小遥平常只点无糖乌龙。阿宁喜欢拿铁。","无糖乌龙","阿宁每次去咖啡店都点拿铁。","拿铁"),
("zh","周六帮我搬书柜的是","周六陆先生来帮我搬书柜。周日林先生来修电灯。","陆先生","林先生周日来我家修电灯。","林先生"),
("zh","修改后的会议日期是","会议原定周一，后来改到周四。","周四","会议原本安排在周一。","周一"),
("zh","我送给妹妹的毕业礼物是","我给妹妹买了钢笔当毕业礼物，给同事买了一盒茶。","钢笔","给同事买的礼物是一盒茶。","茶"),
("zh","我最后选择的编辑器是","最初试用 Atom，之后放弃它，改用 Zed。","Zed","之前下载试用的编辑器是 Atom。","Atom"),
("zh","坏掉的风扇是放在","卧室的风扇坏了，客厅的风扇仍能正常使用。","卧室","客厅还有一台正常使用的风扇。","客厅"),
("zh","我的自行车上次换的部件是","我的自行车上次换了刹车片。弟弟的车换了车链。","刹车片","弟弟的自行车上次更换了车链。","车链"),
("zh","《远山》故事中的旅馆名是","我写的《远山》里，旅馆叫青石客栈。实际旅行住的是海潮宾馆。","青石客栈","我实际旅行住在海潮宾馆。","海潮宾馆"),
("zh","青柳社使用的端口是","青柳社服务端口改成 8042。另一套测试服务用 8024。","8042","测试服务端口为 8024。","8024"),
("zh","维修时确认损坏的器件是","原先怀疑继电器坏了，后来测量确认是保险丝烧断。","保险丝","维修开始前怀疑是继电器的问题。","继电器"),
("zh","阿薇明确不想收到的礼物是","阿薇说不要围巾，她想要一双手套。","围巾","阿薇希望收到一双手套。","手套"),
("zh","最后保留的项目版本是","3.6.2 已经废弃，修复完成后保留 3.6.3。","3.6.3","之前试运行的是 3.6.2。","3.6.2"),
("zh","我借给老陈的书是","我把《潮汐》借给老陈，老陈把《落叶》借给我。","《潮汐》","老陈借给我的书叫《落叶》。","《落叶》"),
("zh","共用备用轴套放在","手摇钻与木工夹具用了同批轴套。剩余轴套存放在东侧柜。","东侧柜","油封剩余库存放在西侧柜。","西侧柜"),
("zh","我的新耳机颜色是","旧耳机是黑色，新耳机换成银色。","银色","旧耳机是黑色。","黑色"),
("zh","我没有报名的课程是","最终报名了陶艺课，摄影课没有报名。","摄影课","我报名参加了陶艺课。","陶艺课"),
("en","The parcel delivered to Jun contained","Jun received a compass. His sister received a notebook."," a compass","Jun's sister received a notebook."," a notebook"),
("en","The final venue for the workshop was","The library was unavailable, so the workshop moved to the museum."," the museum","The library was the original venue."," the library"),
("en","Nora lent Kim her","Nora lent Kim her violin. Kim lent Nora his bicycle."," violin","Kim lent Nora his bicycle."," bicycle"),
("en","The discontinued release is","Release 1.8 was withdrawn; release 1.9 remains supported."," 1.8","Release 1.9 remains supported."," 1.9"),
]
def main():
 root=Path(os.environ["RUNNER_TEMP"])/"dllm"
 manifest=download(root)
 tok=AutoTokenizer.from_pretrained(root,trust_remote_code=False,local_files_only=True)
 mask=tok.mask_token_id
 assert mask is not None
 src=root/"onnx/model_quantized.onnx";patched=root/"onnx/model_cpu_compatible.onnx"
 subprocess.run([sys.executable,"-m","experiments.ma.dllm_constraint.lower_conv",str(src),str(patched)],check=True)
 opts=ort.SessionOptions();opts.intra_op_num_threads=2;opts.inter_op_num_threads=1
 t=time.perf_counter()
 sess=ort.InferenceSession(str(patched),sess_options=opts,providers=["CPUExecutionProvider"])
 load_ms=(time.perf_counter()-t)*1000
 assert {x.name for x in sess.get_inputs()}=={"input_ids","attention_mask"}
 def encode(s):return tok.encode(s,add_special_tokens=False)
 def predict(ids,positions):
  x=np.asarray([ids],dtype=np.int64);t=time.perf_counter()
  logits=sess.run(["logits"],{"input_ids":x,"attention_mask":np.ones_like(x)})[0][0,positions,:].astype(np.float64)
  assert np.isfinite(logits).all()
  logits-=logits.max(axis=-1,keepdims=True)
  logits-=np.log(np.exp(logits).sum(axis=-1,keepdims=True))
  return logits,(time.perf_counter()-t)*1000
 def score(lang,prefix,history,answer):
  # Separate span tokenization; score the same token ids across all evidence conditions.
  # No answer tokens visible at the initial mask positions.
  pre=encode((("历史记录："+history+"\n") if lang=="zh" else ("History: "+history+"\n")) if history else "")+encode(prefix)
  target=encode(answer)
  assert target and mask not in target and len(target)<=16
  positions=list(range(len(pre),len(pre)+len(target)))
  ids=pre+[mask]*len(target)+encode("。" if lang=="zh" else ".")
  assert len(ids)<=256
  l,ms=predict(ids,positions)
  initial=l[np.arange(len(target)),target]
  # One additional conditional reconstruction round. Fill the most confident
  # HALF of masked positions with the model's own top predictions, not gold.
  # Score original target at frozen positions from first pass, remaining from second.
  mixed=initial.copy();pred=l.argmax(axis=-1)
  exact_first=bool(np.array_equal(pred,target))
  k=len(target)//2
  if k:
   confident=sorted(range(len(target)),key=lambda i:(-float(l[i,pred[i]]),i))[:k]
   # avoid making mask token a filled value; treat mask prediction as unresolved.
   confident=[i for i in confident if int(pred[i])!=mask]
   for i in confident:ids[positions[i]]=int(pred[i])
   rest=[i for i in range(len(target)) if i not in confident]
   if confident:
    l2,ms2=predict(ids,[positions[i] for i in rest]);ms+=ms2
    for j,i in enumerate(rest):
     mixed[i]=l2[j,target[i]];pred[i]=int(l2[j].argmax())
  return dict(single=float(initial.mean()),iterative=float(mixed.mean()),first_exact=exact_first,final_exact=bool(np.array_equal(pred,target)),ms=ms,n=len(target))
 bge=BGESmallZhEmbedder(os.environ["SYNORA_MA_MODEL_CACHE"])
 records=[]
 for i,(lang,q,pos,yes,neg,no) in enumerate(CASES):
  qv=bge.encode([q],is_query=True)[0]
  v=bge.encode([pos+" "+yes,neg+" "+no]);bge_scores=(v@qv).tolist()
  results={}
  for label,a in (("yes",yes),("no",no)):
   for hlabel,h in (("none",""),("positive",pos),("negative",neg)):
    results[label+"_"+hlabel]=score(lang,q,h,a)
  rec=dict(i=i,lang=lang,query=q,yes=yes,no=no,positive=pos,negative=neg,bge=bge_scores,results=results)
  for mode in ("single","iterative"):
   r=lambda a,h:results[a+"_"+h][mode]
   # Cross-evidence paired support: correct history + correct candidate versus misleading history + competing candidate.
   # Remove each answer's unconditional fluency prior via log-likelihood gain.
   y=r("yes","positive");n=r("no","negative")
   gy=y-r("yes","none");gn=n-r("no","none")
   rec[mode]=dict(raw=[y,n],gain=[gy,gn],same_evidence=[y,r("no","positive")],context_gain_yes=y-r("yes","negative"),context_gain_no=n-r("no","positive"))
  records.append(rec)
  print("PAIR_CLOZE",i,rec["single"],rec["iterative"],flush=True)
 metrics={}
 for lang in ("all","zh","en"):
  rs=[r for r in records if lang=="all" or r["lang"]==lang]
  d={"pairs":len(rs),"bge_wins":sum(r["bge"][0]>r["bge"][1] for r in rs)}
  for mode in ("single","iterative"):
   d[mode]={name+"_wins":sum(r[mode][name][0]>r[mode][name][1] for r in rs) for name in ("raw","gain","same_evidence")}
   d[mode]["correct_context_improves"]=sum(r[mode]["context_gain_yes"]>0 for r in rs)
   d[mode]["wrong_context_improves_wrong_answer"]=sum(r[mode]["context_gain_no"]>0 for r in rs)
  d["mean_ms_per_condition_two_pass"]=st.mean(v["ms"] for r in rs for v in r["results"].values())
  d["median_ms_per_condition_two_pass"]=st.median(v["ms"] for r in rs for v in r["results"].values())
  metrics[lang]=d
 out=dict(manifest=manifest,revision=REV,cpu_compat_sha256=sha(patched),load_ms=load_ms,peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,metrics=metrics,records=records)
 Path("dllm-cloze-result.json").write_text(json.dumps(out,ensure_ascii=False,indent=2))
 print("CLOZE_METRICS",json.dumps({k:v for k,v in out.items() if k!="records"},ensure_ascii=False),flush=True)
if __name__=="__main__":main()

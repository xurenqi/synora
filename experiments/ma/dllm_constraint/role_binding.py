"""Counterfactual role-binding probe: both worlds contain both values and subjects.
No tuning, no user records. Forward and reverse masked-span likelihoods.
Same target token IDs compared across worlds; no label classification.
"""
import os,sys,time,json,statistics as st,resource,subprocess
from pathlib import Path
import numpy as np
import onnxruntime as ort
from transformers import AutoTokenizer
from .probe import download,sha,REV
from rebuild.ma_runtime.encoder import BGESmallZhEmbedder

# language, two worlds, qA/qB, aA/aB, inverse prefixes for aA/aB, reverse fills for qA/qB
CASES=[
("zh","小安爱喝红茶，小雨爱喝绿茶。","小安爱喝绿茶，小雨爱喝红茶。","小安爱喝的是","小雨爱喝的是","红茶","绿茶","爱喝红茶的是","爱喝绿茶的是","小安","小雨"),
("zh","陆工负责绘制，周工负责审核。","陆工负责审核，周工负责绘制。","陆工负责","周工负责","绘制","审核","负责绘制的是","负责审核的是","陆工","周工"),
("zh","周二送来地图，周五送来相册。","周二送来相册，周五送来地图。","周二送来的是","周五送来的是","地图","相册","送来地图的日期是","送来相册的日期是","周二","周五"),
("zh","旧版使用 XML，新版使用 JSON。","旧版使用 JSON，新版使用 XML。","旧版使用","新版使用"," XML"," JSON","使用 XML 的是","使用 JSON 的是","旧版","新版"),
("zh","姐姐买了围巾，妹妹买了手套。","姐姐买了手套，妹妹买了围巾。","姐姐买的是","妹妹买的是","围巾","手套","买围巾的是","买手套的是","姐姐","妹妹"),
("zh","海边照片在蓝色文件夹，山顶照片在黄色文件夹。","海边照片在黄色文件夹，山顶照片在蓝色文件夹。","海边照片所在文件夹的颜色是","山顶照片所在文件夹的颜色是","蓝色","黄色","蓝色文件夹里是","黄色文件夹里是","海边照片","山顶照片"),
("zh","故事中的城市叫晨港，真实旅行的城市叫青湾。","故事中的城市叫青湾，真实旅行的城市叫晨港。","故事中的城市叫","真实旅行的城市叫","晨港","青湾","晨港是","青湾是","故事中的城市","真实旅行的城市"),
("zh","服务器甲的端口为 7061，服务器乙的端口为 7016。","服务器甲的端口为 7016，服务器乙的端口为 7061。","服务器甲的端口为","服务器乙的端口为"," 7061"," 7016","7061 对应","7016 对应","服务器甲","服务器乙"),
("zh","已停用的版本是 1.4.2，保留的版本是 1.4.3。","已停用的版本是 1.4.3，保留的版本是 1.4.2。","已停用的版本是","保留的版本是"," 1.4.2"," 1.4.3","1.4.2 是","1.4.3 是","已停用的版本","保留的版本"),
("zh","阿雪送给阿云一支钢笔，阿云送给阿雪一本画册。","阿雪送给阿云一本画册，阿云送给阿雪一支钢笔。","阿雪送出的礼物是","阿云送出的礼物是","钢笔","画册","送出钢笔的是","送出画册的是","阿雪","阿云"),
("zh","确认损坏的是保险丝，排除故障的是电容。","确认损坏的是电容，排除故障的是保险丝。","确认损坏的器件是","排除故障的器件是","保险丝","电容","保险丝的检查结论是","电容的检查结论是","确认损坏","排除故障"),
("zh","书房放着地球仪，客厅放着望远镜。","书房放着望远镜，客厅放着地球仪。","书房放着","客厅放着","地球仪","望远镜","地球仪放在","望远镜放在","书房","客厅"),
("zh","报名参加的是陶艺课，取消报名的是摄影课。","报名参加的是摄影课，取消报名的是陶艺课。","报名参加的课程是","取消报名的课程是","陶艺课","摄影课","陶艺课的报名状态是","摄影课的报名状态是","报名参加","取消报名"),
("zh","维修电钻用的是铜轴套，维修水泵用的是橡胶圈。","维修电钻用的是橡胶圈，维修水泵用的是铜轴套。","维修电钻用的是","维修水泵用的是","铜轴套","橡胶圈","铜轴套用来维修","橡胶圈用来维修","电钻","水泵"),
("zh","白鹭工作室选用 SQLite，青禾工作室选用 DuckDB。","白鹭工作室选用 DuckDB，青禾工作室选用 SQLite。","白鹭工作室选用","青禾工作室选用"," SQLite"," DuckDB","选用 SQLite 的是","选用 DuckDB 的是","白鹭工作室","青禾工作室"),
("zh","第一次预约在上午，改期后的预约在下午。","第一次预约在下午，改期后的预约在上午。","第一次预约在","改期后的预约在","上午","下午","上午是","下午是","第一次预约","改期后的预约"),
("en","Mira chose the compass. Leon chose the notebook.","Mira chose the notebook. Leon chose the compass.","Mira chose","Leon chose"," the compass"," the notebook","The compass was chosen by","The notebook was chosen by"," Mira"," Leon"),
("en","The old release uses TOML. The new release uses YAML.","The old release uses YAML. The new release uses TOML.","The old release uses","The new release uses"," TOML"," YAML","TOML is used by","YAML is used by"," the old release"," the new release"),
("en","The canceled booking is on Monday. The confirmed booking is on Friday.","The canceled booking is on Friday. The confirmed booking is on Monday.","The canceled booking is on","The confirmed booking is on"," Monday"," Friday","Monday is the","Friday is the"," canceled booking"," confirmed booking"),
("en","Iris lent Theo a violin. Theo lent Iris a bicycle.","Iris lent Theo a bicycle. Theo lent Iris a violin.","Iris lent Theo","Theo lent Iris"," a violin"," a bicycle","The violin was lent by","The bicycle was lent by"," Iris"," Theo"),
]
def main():
 root=Path(os.environ["RUNNER_TEMP"])/"dllm";manifest=download(root)
 tok=AutoTokenizer.from_pretrained(root,trust_remote_code=False,local_files_only=True)
 mask=tok.mask_token_id;assert mask is not None
 src=root/"onnx/model_quantized.onnx";patched=root/"onnx/model_cpu_compatible.onnx"
 subprocess.run([sys.executable,"-m","experiments.ma.dllm_constraint.lower_conv",str(src),str(patched)],check=True)
 so=ort.SessionOptions();so.intra_op_num_threads=2;so.inter_op_num_threads=1
 sess=ort.InferenceSession(str(patched),sess_options=so,providers=["CPUExecutionProvider"])
 bge=BGESmallZhEmbedder(os.environ["SYNORA_MA_MODEL_CACHE"])
 def enc(s):return tok.encode(s,add_special_tokens=False)
 def score(lang,h,q,a):
  # Same fixed target in both histories: prior and candidate length cancel.
  pre=enc((("历史记录：" if lang=="zh" else "History: ")+h+"\n") if h else "")+enc(q)
  target=enc(a);assert target and mask not in target and len(target)<=16
  ids=pre+[mask]*len(target)+enc("。" if lang=="zh" else ".")
  x=np.asarray([ids],dtype=np.int64);t=time.perf_counter()
  z=sess.run(["logits"],{"input_ids":x,"attention_mask":np.ones_like(x)})[0][0,len(pre):len(pre)+len(target),:].astype(np.float64)
  z-=z.max(axis=-1,keepdims=True);z-=np.log(np.exp(z).sum(axis=-1,keepdims=True))
  assert np.isfinite(z).all()
  return float(z[np.arange(len(target)),target].mean()),(time.perf_counter()-t)*1000
 rows=[]
 for i,(lang,h0,h1,q0,q1,a0,a1,r0,r1,b0,b1) in enumerate(CASES):
  histories=[h0,h1];queries=[q0,q1];answers=[a0,a1];inverse=[r0,r1];subjects=[b0,b1]
  # Precompute all 2x2x2 forward/reverse values; no gold completion is injected into masks.
  F={};R={};B={};ms=[]
  for w,h in enumerate(histories):
   for q in range(2):
    qv=bge.encode([queries[q]],is_query=True)[0]
    vs=bge.encode([h+" "+a for a in answers])
    for a in range(2):
     F[w,q,a],t=score(lang,h,queries[q],answers[a]);ms.append(t)
     R[w,q,a],t=score(lang,h,inverse[a],subjects[q]);ms.append(t)
     B[w,q,a]=float(vs[a]@qv)
  # 4 fixed query/answer combinations: matched history must beat swapped history.
  # 4 in-world rankings: correct candidate must beat the alternate.
  scores={"bge":B,"forward":F,"reverse":R,"both":{k:(F[k]+R[k])/2 for k in F}}
  metrics={}
  for key,v in scores.items():
   hdiff=[v[q^a,q,a]-v[1^(q^a),q,a] for q in range(2) for a in range(2)]
   cdiff=[v[w,q,w^q]-v[w,q,1^(w^q)] for w in range(2) for q in range(2)]
   # Double difference removes answer fluency and world-global preference.
   interaction=(v[0,0,0]+v[0,1,1]-v[0,0,1]-v[0,1,0])-(v[1,0,0]+v[1,1,1]-v[1,0,1]-v[1,1,0])
   metrics[key]={"history_margins":hdiff,"candidate_margins":cdiff,"interaction":interaction}
  rows.append(dict(i=i,lang=lang,histories=histories,queries=queries,answers=answers,metrics=metrics,ms=ms))
  print("ROLE_CASE",i,json.dumps(metrics,ensure_ascii=False),flush=True)
 totals={}
 for lang in ("all","zh","en"):
  rs=[r for r in rows if lang=="all" or r["lang"]==lang]
  totals[lang]={}
  for method in ("bge","forward","reverse","both"):
   m=[r["metrics"][method] for r in rs]
   totals[lang][method]={"history_wins":sum(x>0 for r in m for x in r["history_margins"]),"candidate_wins":sum(x>0 for r in m for x in r["candidate_margins"]),"pairs":4*len(m),"interaction_wins":sum(r["interaction"]>0 for r in m),"world_pairs":len(m),"all_four_history":sum(all(x>0 for x in r["history_margins"]) for r in m)}
  totals[lang]["mean_mask_call_ms"]=st.mean(t for r in rs for t in r["ms"])
 out={"model_revision":REV,"model_hash":sha(patched),"manifest":manifest,"peak_rss_mib":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,"metrics":totals,"records":rows}
 Path("dllm-role-result.json").write_text(json.dumps(out,ensure_ascii=False,indent=2))
 print("ROLE_METRICS",json.dumps({k:v for k,v in out.items() if k!="records"},ensure_ascii=False),flush=True)
if __name__=="__main__":main()

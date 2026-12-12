"""Isolated evidence discrimination probe. No user records or model API.
The labels are choices at masked positions, not free-generated facts.
Single-mask classification and two-mask iterative completion are hypotheses,
not claimed pretrained entailment heads or a production diffusion algorithm.
"""
import os,json,time,hashlib,resource,statistics as st,subprocess,sys
from pathlib import Path
import numpy as np
import onnxruntime as ort
from huggingface_hub import HfApi,hf_hub_download
from transformers import AutoTokenizer
from rebuild.ma_runtime.encoder import BGESmallZhEmbedder

REPO="kucukkanat/LFM2.5-Encoder-350M-Diffusion-ONNX"
REV="ef1849c795f2187d2c456d0741a3c00e619fd3f1"
# Query, evidence path, supported answer, competing path, unsupported answer.
# Different domains and relation patterns; no reused 200-question templates.
CASES=[
("zh","我最喜欢吃哪种水果？","我喜欢酸甜的水果。橘子是我最喜欢吃的。","橘子","朋友最喜欢吃桃子。我偶尔给她买桃子。","桃子"),
("zh","周三是谁陪我去医院的？","周三我去复诊，小林陪我一起去。","小林","小赵周四陪他妈妈去医院。","小赵"),
("zh","上次在海边捡到的东西现在放哪？","海边捡到一块玻璃。回家后把它放在书架顶层。","书架顶层","河边捡过一块石头。它放在书桌抽屉。","书桌抽屉"),
("zh","新版日志解析器还在用正则吗？","旧版依靠正则提取字段。新版已改为结构化 JSON 解析。","不用正则，改为 JSON 解析","旧版日志解析器使用正则。","仍使用正则"),
("zh","阿岚希望生日收到什么？","阿岚想要一本植物图鉴。她明确说不需要香水。","植物图鉴","阿岚不需要香水。","香水"),
("zh","那个周末最后去了哪个公园？","原定去南湖公园，后来下雨。周日改去了梅溪公园。","梅溪公园","原定去南湖公园。","南湖公园"),
("zh","我家的猫为什么不吃那款猫粮？","给团团换了鱼肉猫粮，它吃了会呕吐，兽医建议停用。","吃了会呕吐","邻居的猫不吃鸡肉猫粮，因为不喜欢味道。","不喜欢味道"),
("zh","我和阿森上次讨论的项目选了哪个数据库？","阿森提议 PostgreSQL，我建议 SQLite。最终项目决定用 SQLite。","SQLite","阿森最初提议 PostgreSQL。","PostgreSQL"),
("zh","哪张照片是姐姐拍的？","姐姐拍的是雪山日出，弟弟拍的是湖面倒影。","雪山日出","弟弟拍的是湖面倒影。","湖面倒影"),
("zh","我当时有没有买那把吉他？","试弹后觉得琴颈不合适。最后没买。","没有买","试弹了那把吉他。","买了"),
("zh","上周取消的预约后来改到哪天？","周二预约取消。工作人员帮我改到了周五。","周五","另一个预约原定周六。","周六"),
("zh","星河工作室的收件地址是哪里？","星河工作室搬到青石路17号。星河书店仍在青石路71号。","青石路17号","星河书店地址为青石路71号。","青石路71号"),
("zh","哪位同事负责审核图纸而不是绘制？","周工绘图，何工负责审核，李工负责归档。","何工","周工绘图。","周工"),
("zh","关于那次旅行的小说里，主人公住在哪？","我写的小说中，主人公住在北港旅店。现实旅行时我住在东岸民宿。","北港旅店","现实旅行时我住在东岸民宿。","东岸民宿"),
("zh","那只旧手表是我送给谁的？","我把旧手表送给堂哥。朋友借走了我的新手表。","堂哥","朋友借走了我的新手表。","朋友"),
("zh","我决定不再使用哪个旧版本？","2.7.1 有数据问题，决定停止使用。2.7.10 是修复版本。","2.7.1","2.7.10 是修复版本。","2.7.10"),
("en","Which tea does Mira prefer?","Mira prefers jasmine tea. Her brother prefers mint tea.","jasmine tea","Her brother prefers mint tea.","mint tea"),
("en","Who lent the camera to Alex?","Dina lent her camera to Alex. Alex later lent his tripod to Sam.","Dina","Alex lent his tripod to Sam.","Sam"),
("en","Where did the spare key end up?","The spare key was first in the drawer, then moved to the green jar.","green jar","The spare key was initially in the drawer.","drawer"),
("en","Did Lee accept the offer?","Lee considered the offer but ultimately declined it.","No","Lee considered the offer.","Yes"),
]
def sha(p):
 h=hashlib.sha256()
 with open(p,"rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
 return h.hexdigest()

def download(root):
 info=HfApi().model_info(REPO,revision=REV,files_metadata=True)
 assert info.sha==REV
 files={s.rfilename:s for s in info.siblings}
 manifest={}
 for name in ("config.json","tokenizer.json","tokenizer_config.json","special_tokens_map.json","chat_template.jinja","onnx/model_quantized.onnx"):
  if name not in files:
   if name in ("special_tokens_map.json","chat_template.jinja"):continue
   raise ValueError(name)
  p=Path(hf_hub_download(REPO,name,revision=REV,local_dir=root))
  s=files[name]
  digest=sha(p)
  assert s.size is None or p.stat().st_size==s.size
  if s.lfs:assert digest==s.lfs.sha256
  manifest[name]={"size":p.stat().st_size,"sha256":digest}
 return manifest

def main():
 root=Path(os.environ["RUNNER_TEMP"])/"dllm"
 manifest=download(root)
 tok=AutoTokenizer.from_pretrained(root,trust_remote_code=False,local_files_only=True)
 mask=tok.mask_token_id
 assert mask is not None
 # Choices must be exactly one token each; explicit control rather than generated text.
 choices=[tok.encode(x,add_special_tokens=False) for x in ("A","B")]
 assert all(len(x)==1 for x in choices) and choices[0]!=choices[1],choices
 a,b=[x[0] for x in choices]
 source=root/"onnx/model_quantized.onnx"
 patched=root/"onnx/model_cpu_compatible.onnx"
 subprocess.run([sys.executable,"-m","experiments.ma.dllm_constraint.lower_conv",str(source),str(patched)],check=True)
 print("CPU_COMPAT_MODEL_SHA256",sha(patched),flush=True)
 so=ort.SessionOptions();so.intra_op_num_threads=2;so.inter_op_num_threads=1
 start=time.perf_counter()
 sess=ort.InferenceSession(str(patched),sess_options=so,providers=["CPUExecutionProvider"])
 load_ms=(time.perf_counter()-start)*1000
 assert {x.name for x in sess.get_inputs()}=={"input_ids","attention_mask"}
 assert "logits" in [x.name for x in sess.get_outputs()]
 def infer(ids,positions):
  t=time.perf_counter()
  x=np.asarray([ids],dtype=np.int64)
  l=sess.run(["logits"],{"input_ids":x,"attention_mask":np.ones_like(x)})[0][0,positions,:]
  assert np.isfinite(l[:,[a,b]]).all()
  return l[:,a]-l[:,b],(time.perf_counter()-t)*1000
 def prompt(q,p,c,swap,dual):
  yes,no=("B","A") if swap else ("A","B")
  inst=("仅根据历史证据判断候选是否完整支持问题的答案，不要凭常识补全。"
  +f"支持选{yes}，不支持、主体错误、关系错误或未明确说明选{no}。\n"
  +f"问题：{q}\n历史证据：{p}\n候选答案：{c}\n")
  if dual:inst+="请按顺序输出两个选项：主体和关系匹配吗？候选答案被证据支持吗？"
  else:inst+="仅输出一个选项。"
  # Use the model's chat template if shipped; otherwise test raw instruction format and record.
  s=tok.apply_chat_template([{"role":"user","content":inst}],tokenize=False,add_generation_prompt=True) if tok.chat_template else inst+"\nAnswer:"
  ids=tok.encode(s,add_special_tokens=False)
  if dual:
   # Two labeled masked positions; fill subject then predict support again.
   ids+=tok.encode("Subject: ",add_special_tokens=False)+[mask]+tok.encode("\nSupport: ",add_special_tokens=False)+[mask]
  else:ids+=[mask]
  positions=[i for i,v in enumerate(ids) if v==mask]
  assert len(positions)==(2 if dual else 1) and len(ids)<=384
  return ids,positions
 def score(q,p,c,swap):
  ids,pos=prompt(q,p,c,swap,False)
  logits,ms=infer(ids,pos)
  sign=-1 if swap else 1
  s1=float(logits[0])*sign
  ids,pos=prompt(q,p,c,swap,True)
  l1,t1=infer(ids,pos)
  ids[pos[0]]=a if l1[0]>=0 else b
  l2,t2=infer(ids,[pos[1]])
  return s1,float(l2[0])*sign,ms,t1+t2,len(ids)
 bge=BGESmallZhEmbedder(os.environ["SYNORA_MA_MODEL_CACHE"])
 records=[]
 for i,(lang,q,pp,pc,np_,nc) in enumerate(CASES):
  qv=bge.encode([q],is_query=True)[0]
  v=bge.encode([pp+" "+pc,np_+" "+nc])
  cosine=(v@qv).tolist()
  for label,p,c,cos in [(1,pp,pc,cosine[0]),(0,np_,nc,cosine[1])]:
   first=score(q,p,c,False);second=score(q,p,c,True)
   records.append({"i":i,"lang":lang,"label":label,"q":q,"path":p,"candidate":c,
    "bge":cos,"single":(first[0]+second[0])/2,"iterative":(first[1]+second[1])/2,
    "single_order_agree":bool((first[0]>0)==(second[0]>0)),
    "iterative_order_agree":bool((first[1]>0)==(second[1]>0)),
    "single_ms":[first[2],second[2]],"iterative_ms":[first[3],second[3]],"tokens":first[4]})
  print("PAIR",i,records[-2]["single"],records[-1]["single"],records[-2]["iterative"],records[-1]["iterative"],flush=True)
 result={"manifest":manifest,"model_revision":REV,"cpu_compat_sha256":sha(patched),"chat_template":bool(tok.chat_template),"model_load_ms":load_ms,
 "peak_process_rss_mib":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,"records":records,"metrics":{}}
 for lang in ("all","zh","en"):
  rs=[r for r in records if lang=="all" or r["lang"]==lang]
  metrics={}
  for key in ("bge","single","iterative"):
   pos=[r for r in rs if r["label"]==1];neg=[r for r in rs if r["label"]==0]
   wins=sum(p[key]>n[key] for p,n in zip(pos,neg))
   metrics[key]={"pairwise":wins,"pairs":len(pos)}
   if key!="bge":
    metrics[key].update(correct_retained=sum(r[key]>0 for r in pos),wrong_rejected=sum(r[key]<=0 for r in neg),
      order_agree=sum(r[key+"_order_agree"] for r in rs),median_ms=st.median(t for r in rs for t in r[key+"_ms"]),
      mean_ms=st.mean(t for r in rs for t in r[key+"_ms"]))
  result["metrics"][lang]=metrics
 Path("dllm-probe-result.json").write_text(json.dumps(result,ensure_ascii=False,indent=2))
 print("METRICS",json.dumps({k:v for k,v in result.items() if k!="records"},ensure_ascii=False),flush=True)
if __name__=="__main__":main()

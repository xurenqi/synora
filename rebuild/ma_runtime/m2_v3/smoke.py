"""Actual native BGE and normal MA bridge smoke. No production data."""
import os
from rebuild import ma_unified
rows=[]
texts=["修老钟表时游丝变形","周师傅推荐精密维修室","去年赤道仪传动齿轮有误差","周师傅调过赤道仪","预约维修要在周六","花盆排水孔堵住了","薄荷已经浇水"]
for i,t in enumerate(texts):rows.append(dict(id=f"{i:032d}:user",parent=f"{i-1:032d}:user" if i not in (0,2,5) else "",day=20000+i/100,text=t))
q="钟表和赤道仪共同维修的人推荐什么地方？"
def run(mode):
    os.environ["SYNORA_MA_M2_MODE"]=mode
    return ma_unified.propose((rows,set(),{},{}),"synthetic","new",q,{"route":"B"},20001*86400,[])
old=run("off");new=run("review")
assert new["candidates"][:len(old["candidates"])]==old["candidates"],(old,new)
assert new["diagnostics"]["gate_accepted"]==old["diagnostics"]["gate_accepted"]
assert "m2" in new["diagnostics"],new["diagnostics"]
d=new["diagnostics"]["m2"];assert d["state"]=="completed",d
assert d["edges"]<=2000 and d["nodes"]<=48 and d["steps"]<=10,d
extra=new["candidates"][len(old["candidates"]):]
assert len(extra)<=2 and all(x["confidence"]=="tentative" and x["retriever"]=="M2" for x in extra)
print("NATIVE_M2_SMOKE",d,"extra",len(extra))

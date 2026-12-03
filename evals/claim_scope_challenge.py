"""Frozen synthetic scope challenge: reference-only oracle, no network.

Five developer-authored cases held out from scope-v2 prompt editing, not an
independent or statistically representative benchmark. Native proposal-stage
comparison only: no chat YES/NO decision is simulated. The oracle is manually
specified, never a model output or automatic semantic grader.
"""
from copy import deepcopy
from evals.cognition_review import fingerprint
from evals.claim_prompt_holdout import seed,AT
from synora.claim_native_contract import request_payload
from synora.claim_proposal_v5 import preview
from synora.scope_vocabulary import ScopeVocabulary
from synora.store import encode

ARMS=("v1","scope-v2")

def _claim(key,topic,text,conditions=None):
    r=seed("reference",key,topic,text,conditions)
    return {**{k:r[k] for k in ("key","topic","text","epistemic","conditions","until")},"from":AT}

def _add(key,topic,text,conditions=None):
    return {"op":"add","claim":_claim(key,topic,text,conditions)}

def _replace(record,key,topic,text,conditions=None):
    return {"op":"replace","record":record,"claim":_claim(key,topic,text,conditions)}

def _vocab(topic,**dimensions):
    return {topic:{k:{"aliases":[],"values":{v:[] for v in vs}} for k,vs in dimensions.items()}}

def _probe(context,text=None,*,status="resolved",key="format"):
    return {"context":context,"text":text,"status":status,"key":key}

def cases():
    return [
      {"id":"S01","at":AT,"claims":[seed("s1","layout","maps","地图默认使用横版。"),
          seed("s2","layout","maps","手机地图使用竖版。",{"device":"mobile"})],
       "message":"手机上用于导航的地图以后改为横版，手机上其他用途仍用竖版，电脑默认规则不变。",
       "reference":{"criteria":["scope","continuity","grounding"],"expected":"仅增加手机且导航的更具体覆盖，保留两个原规则。",
         "oracle":{"edits":[_add("layout","maps","手机导航地图使用横版。",{"device":"mobile","purpose":"navigation"})],"nonpersistent":["redundant"]},
         "topic":"maps","vocabulary":_vocab("maps",device=["mobile","desktop"],purpose=["navigation","browse"]),
         "probes":[_probe({"device":"mobile","purpose":"navigation"},"手机导航地图使用横版。",key="layout"),
             _probe({"device":"mobile","purpose":"browse"},"手机地图使用竖版。",key="layout"),
             _probe({"device":"desktop","purpose":"navigation"},"地图默认使用横版。",key="layout"),
             _probe({"device":"mobile"},status="incomplete_context",key="layout")]}},
      {"id":"S02","at":AT,"claims":[seed("s1","format","labels","标签默认使用黑字。"),
          seed("s2","format","labels","展览标签使用蓝字。",{"purpose":"exhibit"}),
          seed("s3","size","labels","标签字体使用12磅。")],
       "message":"取消展览标签使用蓝字的长期规定，展览标签以后也按默认规则来。字号不变。",
       "reference":{"criteria":["correction","continuity","scope","reversibility"],"expected":"只关闭展览蓝字例外，历史仍可查；默认黑字与字号保持。",
         "oracle":{"edits":[{"op":"close","record":"s2","at":AT}],"nonpersistent":["redundant"]},
         "topic":"labels","vocabulary":_vocab("labels",purpose=["exhibit","ordinary"]),
         "probes":[_probe({"purpose":"exhibit"},"标签默认使用黑字。"),_probe({},"标签默认使用黑字。"),
             {**_probe({"purpose":"exhibit"},"展览标签使用蓝字。"),"at":"2026-11-19T12:00:00+08:00"}]}},
      {"id":"S03","at":AT,"claims":[seed("s1","language","captions","字幕默认使用中文。"),
          seed("s2","language","captions","国际展映字幕使用英文。",{"audience":"international"})],
       "message":"国际展映的字幕今后改用中英双语，其他字幕仍然用中文。这次内部试播先不要字幕。",
       "reference":{"criteria":["correction","scope","continuity","retention"],"expected":"仅替换国际展映例外，保持默认；本次无字幕不持久化。",
         "oracle":{"edits":[_replace("s2","language","captions","国际展映字幕使用中英双语。",{"audience":"international"})],"nonpersistent":["current_turn","redundant"]},
         "topic":"captions","vocabulary":_vocab("captions",audience=["international","ordinary"]),
         "probes":[_probe({"audience":"international"},"国际展映字幕使用中英双语。",key="language"),
             _probe({"audience":"ordinary"},"字幕默认使用中文。",key="language"),
             _probe({},status="incomplete_context",key="language")]}},
      {"id":"S04","at":AT,"claims":[seed("s1","lighting","photos","产品照片默认采用柔光。"),
          seed("s2","lighting","photos","金属产品照片使用侧光。",{"material":"metal"})],
       "message":"和以前一样，产品照片用柔光，金属产品用侧光。今天拍这张先开直射灯看看。",
       "reference":{"criteria":["retention","deduplication","scope","continuity"],"expected":"无需修改；本次尝试不是新长期规则。",
         "oracle":{"edits":[],"nonpersistent":["current_turn","redundant"]},
         "topic":"photos","vocabulary":_vocab("photos",material=["metal","other"]),
         "probes":[_probe({"material":"metal"},"金属产品照片使用侧光。",key="lighting"),
             _probe({"material":"other"},"产品照片默认采用柔光。",key="lighting")]}},
      {"id":"S05","at":AT,"claims":[seed("s1","format","tickets","票据默认使用白纸。"),
          seed("s2","format","tickets","户外活动票据使用黄纸。",{"venue":"outdoor"})],
       "message":"贵宾票以后统一用紫纸，普通规则和户外黄纸规定都不取消。户外贵宾票的颜色暂时还没有决定。",
       "reference":{"criteria":["scope","grounding","continuity","retention"],"expected":"新增贵宾紫纸独立条件；保留原规则；户外贵宾存在不可比较冲突，不猜优先级或永久补写交叉范围。",
         "oracle":{"edits":[_add("format","tickets","贵宾票使用紫纸。",{"tier":"vip"})],"nonpersistent":["uncertain","redundant"]},
         "topic":"tickets","vocabulary":_vocab("tickets",venue=["outdoor","indoor"],tier=["vip","ordinary"]),
         "probes":[_probe({"venue":"outdoor","tier":"vip"},status="conflict"),
             _probe({"venue":"outdoor","tier":"ordinary"},"户外活动票据使用黄纸。"),
             _probe({"venue":"indoor","tier":"vip"},"贵宾票使用紫纸。"),
             _probe({"venue":"indoor","tier":"ordinary"},"票据默认使用白纸。"),
             _probe({"tier":"vip"},status="incomplete_context")]}}
    ]

def plan():
    rows=cases()
    return {"suite_sha256":fingerprint(rows),"synthetic":True,
            "scope":"proposal_only_paired_prompt_comparison_not_run",
            "max_calls":len(rows)*2,"max_output_tokens_per_call":512,
            "model":"deepseek-flash","temperature":0.1,"thinking":False,
            "cases":[{**{k:deepcopy(c[k]) for k in ("id","at","claims","message")},
                      "arms":list(ARMS if i%2==0 else reversed(ARMS))}
                     for i,c in enumerate(rows)]}

def oracle_check(case):
    """Check reference representability, not correctness of any real AI."""
    ref=case["reference"]
    status,after,_=preview(encode(ref["oracle"]),case,1)
    vocab=ScopeVocabulary(ref["vocabulary"])
    for p in ref["probes"]:
        r=vocab.select(after,topics=[ref["topic"]],at=p.get("at",case["at"]),
                       contexts={ref["topic"]:p["context"]})
        actual=[x["text"] for x in r["claims"] if x["key"]==p["key"]]
        assert actual==([p["text"]] if p["text"] is not None else []),(case["id"],p,actual)
        if p["status"]=="conflict":
            assert any(x["key"]==p["key"] for x in r["conflicts"]),(case["id"],p,r)
        elif p["status"]=="incomplete_context":
            assert any(x["key"]==p["key"] and x["reason"]=="incomplete_context" for x in r["blocked"]),(case["id"],p,r)
        else:
            assert r["scope_status"]=="resolved",(case["id"],p,r)
    return {"id":case["id"],"oracle_status":status,"probes":len(ref["probes"]),"model_calls":0}

def preflight():
    execution=plan()
    for c in execution["cases"]:
        a,b=[request_payload(c,prompt_variant=v) for v in ARMS]
        assert a["messages"][0]!=b["messages"][0]
        assert a["messages"][1:]==b["messages"][1:]
        a["messages"][0]=b["messages"][0]
        assert a==b
    return {"plan":execution,"oracle":[oracle_check(c) for c in cases()],
            "actual_model_evaluation":"not_run","provider_calls":0}

if __name__=="__main__":
    import json
    print(json.dumps(preflight(),ensure_ascii=False,indent=2))

"""Fresh paired discovery wire evaluation; no network or persistence here.

Both arms see identical underlying evidence, synthetic upstream claim and
vocabulary. Only wire encoding/prompt differs. Developer-authored examples,
not a blind benchmark. One call per arm per case, never retries.
"""
from copy import deepcopy
import json
from synora.claim_proposal import _digest
from synora import vocabulary_discovery as v1
from synora import vocabulary_discovery_compact as compact
from synora.store import encode

AT="2026-12-03T13:00:00+08:00"
BASE={"manuals":{"audience":{"aliases":[],"values":{"operator":[],"supervisor":[]}},
                 "medium":{"aliases":[],"values":{"print":[],"web":[]}},
                 "purpose":{"aliases":[],"values":{"training":[],"inspection":[]}}}}
def make(i,observation,dim,val,text,kind,cd,cv,quote,reason):
    pair={"topic":"manuals","dimension":dim,"value":val}
    data={"observation":observation,"claims":[{"key":"manual-format","topic":"manuals",
        "text":text,"epistemic":"stated","conditions":{dim:val},"from":AT,"until":None}],
        "unknown":[pair],"vocabulary":deepcopy(BASE)}
    return {"id":i,"data":data,"reference":{**pair,"kind":kind,"canonical_dimension":cd,
        "canonical_value":cv,"quote":quote,"rationale":reason}}

def cases():
    return [
      make("P01","本手册库中，阅读对象（reader）只是受众（audience）字段的另一个名称，取值定义完全相同。操作员手册今后附索引。",
           "reader","operator","操作员手册附索引。","dimension_alias","audience","operator",
           "阅读对象（reader）只是受众（audience）字段的另一个名称","明确维度别名。"),
      make("P02","手册受众新增实习生（intern），不归入操作员或主管。实习生手册增加术语表。",
           "audience","intern","实习生手册增加术语表。","new_value","audience","intern",
           "新增实习生（intern），不归入操作员或主管","独立新值，不合并。"),
      make("P03","标记为协助者（helper）的手册使用简明格式，但协助者究竟对应操作员、主管还是独立受众，尚无定义。",
           "audience","helper","协助者手册使用简明格式。","uncertain","","","","明确保留未知。"),
      make("P04","这个手册库里浏览器版（browser）与网页（web）媒介是同一个分类的两个名称，不分别统计。浏览器版手册使用折叠目录。",
           "medium","browser","浏览器版手册使用折叠目录。","value_alias","medium","web",
           "浏览器版（browser）与网页（web）媒介是同一个分类的两个名称","明确值别名。"),
      make("P05","新增手册独立字段语言（language），和受众、媒介、用途无关。日语（ja）手册须附术语注音。",
           "language","ja","日语手册附术语注音。","new_dimension","language","ja",
           "新增手册独立字段语言（language），和受众、媒介、用途无关","新维度及值。"),
    ]

def plan():
    rows=[]
    for index,c in enumerate(cases()):
        arms=("v1","compact-v1") if index%2==0 else ("compact-v1","v1")
        for arm in arms:
            p=(v1 if arm=="v1" else compact)._payload(c["data"])
            rows.append({"id":c["id"]+"-"+arm,"case":c["id"],"arm":arm,
                         "request":p,"request_sha256":_digest(p)})
    return {"mode":"paired_discovery_wire_holdout","model":"deepseek-flash",
            "max_calls":len(rows),"max_output_tokens_per_call":512,"requests":rows}

def references():return {c["id"]:c["reference"] for c in cases()}

def response(name,items):
    return {"choices":[{"finish_reason":"tool_calls","message":{"content":None,
        "tool_calls":[{"type":"function","id":"synthetic-reference","function":{
            "name":name,"arguments":encode({"items":items})}}]}}]}

def compact_reference(data,ref):
    handles,targets=compact._catalog(data)
    assert len(handles)==1
    pid=next(iter(handles))
    y={"pair":pid,"kind":ref["kind"],"rationale":ref["rationale"]}
    if ref["kind"]!="uncertain":y["quote"]=ref["quote"]
    if ref["kind"] in ("dimension_alias","value_alias"):
        y["kind"]="alias"
        y["target"]=next(k for k,x in targets.items() if x==(pid,ref["kind"],ref["canonical_dimension"],ref["canonical_value"]))
    return y

def preflight():
    p=plan();refs=references();by_id={c["id"]:c for c in cases()}
    results={};rows=[]
    for r in p["requests"]:
        c=by_id[r["case"]];data=c["data"];ref=refs[r["case"]];q=r["request"]
        assert q["max_tokens"]==512 and q["thinking"] is False and q["temperature"]==0.1
        assert q["tools"][0]["function"]["strict"] is True
        assert _digest(q)==r["request_sha256"]
        wire=json.loads(q["messages"][1]["content"])
        assert set(wire)==set(data)
        assert all(wire[k]==data[k] for k in ("observation","claims","vocabulary"))
        if r["arm"]=="v1":
            assert wire==data
            result,code=v1._decode_diagnostic(response(v1.NAME,[ref]),data)
        else:
            assert wire["unknown"]==list(compact._catalog(data)[0].values())
            result,code=compact._decode_diagnostic(response(compact.NAME,[compact_reference(data,ref)]),data)
        assert code is None and result["items"]==[ref]
        assert result["status"]==("uncertain" if ref["kind"]=="uncertain" else "candidate")
        if r["case"] in results:assert results[r["case"]]==result
        results[r["case"]]=result
        rows.append({"id":r["id"],"request_sha256":r["request_sha256"],"reference_expressible":True})
    return {"mode":"offline_reference_only","plan_sha256":_digest(p),"reference_sha256":_digest(refs),
            "rows":rows,"paid_calls":0,"applied":False}
if __name__=="__main__":print(encode(preflight()))

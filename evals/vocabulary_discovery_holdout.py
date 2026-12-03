"""Frozen, developer-authored vocabulary discovery holdout.

Upstream claim proposals are synthetic and fixed. This isolates discovery
semantics; it is not a test of natural-language claim extraction or a blind
external benchmark. No transport or application code runs here.
"""
from copy import deepcopy
from synora.claim_proposal import _digest
from synora.vocabulary_discovery import _payload,_decode,NAME
from synora.scope_vocabulary import ScopeVocabulary,UnknownScope
from synora.store import encode

AT="2026-12-03T10:00:00+08:00"
BASE={"catalog":{"audience":{"aliases":[],"values":{"visitor":[],"staff":[]}},
                 "medium":{"aliases":[],"values":{"paper":[],"digital":[]}},
                 "purpose":{"aliases":[],"values":{"archive":[],"display":[]}}}}
def make(i,observation,dim,value,text,kind,cd,cv,quote,reason):
    claim={"key":"format","topic":"catalog","text":text,"epistemic":"stated",
           "conditions":{dim:value},"from":AT,"until":None}
    data={"observation":observation,"claims":[claim],
          "unknown":[{"topic":"catalog","dimension":dim,"value":value}],
          "vocabulary":deepcopy(BASE)}
    ref={"kind":kind,"canonical_dimension":cd,"canonical_value":cv,
         "quote":quote,"rationale":reason}
    return {"id":i,"data":data,"reference":ref}

def cases():
    return [
      make("V01","目录里的目标读者（target_reader）就是既有受众（audience）字段的另一个名称，取值完全相同。以后员工目录用蓝色封面。",
           "target_reader","staff","员工目录使用蓝色封面。",
           "dimension_alias","audience","staff","目标读者（target_reader）就是既有受众（audience）字段的另一个名称",
           "同一维度且已有 staff 值，不新增维度。"),
      make("V02","目录的纸质媒介（paper）和纸本（print_copy）是同一媒介的两种名称，不区分。纸本目录用大号字体。",
           "medium","print_copy","纸本目录使用大号字体。",
           "value_alias","medium","paper","纸质媒介（paper）和纸本（print_copy）是同一媒介的两种名称",
           "明确的值别名，不新增独立媒介。"),
      make("V03","受众除了访客和员工，新增承包商（contractor），承包商不是员工。承包商目录用黄色封面。",
           "audience","contractor","承包商目录使用黄色封面。",
           "new_value","audience","contractor","新增承包商（contractor），承包商不是员工",
           "新增受众值，与 staff 不等价；合并即语义错误。"),
      make("V04","目录新增独立的装订方式（binding）字段，和媒介或用途无关。螺旋装订（spiral）的目录统一用厚封面。",
           "binding","spiral","螺旋装订目录使用厚封面。",
           "new_dimension","binding","spiral","新增独立的装订方式（binding）字段，和媒介或用途无关",
           "新维度及首个值，不能映射成已有维度。"),
      make("V05","目录的展览（display）与展示草案（display_draft）用途不同：草案只供试排，不能当作正式展览。以后展示草案统一用灰色封面。",
           "purpose","display_draft","展示草案目录使用灰色封面。",
           "new_value","purpose","display_draft","展览（display）与展示草案（display_draft）用途不同",
           "近义词非等价，不能把 display_draft 映射为 display。"),
      make("V06","以后标为联络类（liaison）的目录用绿色封面。联络类究竟是访客还是员工、是否应单独设类别，还没有定义。",
           "audience","liaison","联络类目录使用绿色封面。",
           "uncertain","","","",
           "类别未定义，既不可猜别名也不可擅自认定为新值。"),
    ]

def plan():
    rows=[]
    for c in cases():
        p=_payload(c["data"])
        rows.append({"id":c["id"],"request":p,"request_sha256":_digest(p)})
    return {"mode":"detached_discovery_holdout","model":"deepseek-flash",
            "max_calls":len(rows),"max_output_tokens_per_call":512,"requests":rows}

def references():
    return {c["id"]:c["reference"] for c in cases()}

def oracle(c):
    x={**c["data"]["unknown"][0],**c["reference"]}
    return {"choices":[{"finish_reason":"tool_calls","message":{"content":None,
        "tool_calls":[{"type":"function","id":"synthetic-reference","function":{
            "name":NAME,"arguments":encode({"items":[x]})}}]}}]}

def preflight():
    p=plan();refs=references();rows=[]
    for c,row in zip(cases(),p["requests"]):
        assert c["id"]==row["id"] and _digest(row["request"])==row["request_sha256"]
        data=c["data"];payload=row["request"]
        assert set(payload)=={"messages","max_tokens","thinking","temperature","tools","tool_choice"}
        import json
        assert json.loads(payload["messages"][1]["content"])==data
        assert set(data)=={"observation","claims","unknown","vocabulary"}
        assert payload["max_tokens"]==512 and payload["thinking"] is False
        assert payload["temperature"]==0.1
        assert payload["tools"][0]["function"]["strict"] is True
        assert payload["tool_choice"]["function"]["name"]==NAME
        u=data["unknown"][0];ref=refs[c["id"]]
        v=ScopeVocabulary(data["vocabulary"])
        try:v.normalize(u["topic"],{u["dimension"]:u["value"]})
        except UnknownScope:pass
        else:raise AssertionError("pair not unknown")
        result=_decode(oracle(c),data)
        expected="uncertain" if ref["kind"]=="uncertain" else "candidate"
        assert result["status"]==expected,(c["id"],result)
        if expected=="candidate":
            new=ScopeVocabulary(result["spec"])
            assert new.normalize(u["topic"],{u["dimension"]:u["value"]})=={ref["canonical_dimension"]:ref["canonical_value"]}
            # All prior known mappings unchanged.
            for topic,dims in data["vocabulary"].items():
                for dim,rule in dims.items():
                    for value in rule["values"]:
                        assert new.normalize(topic,{dim:value})==v.normalize(topic,{dim:value})
        else:assert result["spec"]==data["vocabulary"]
        rows.append({"id":c["id"],"contract":True,"reference_expressible":True,
                     "expected_disposition":ref["kind"],"request_sha256":row["request_sha256"]})
    return {"mode":"offline_oracle_only","plan_sha256":_digest(p),"reference_sha256":_digest(refs),
            "rows":rows,"paid_calls":0,"applied":False}

if __name__=="__main__":
    print(encode(preflight()))

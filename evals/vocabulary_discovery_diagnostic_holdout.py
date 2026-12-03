"""Four new, frozen discovery diagnostic cases. No transport in this file.

Independent synthetic upstream proposals; developer-authored, not a blind
benchmark or a repeat of V01-V06. Original prompt and schema unchanged.
"""
from copy import deepcopy
import json
from synora.claim_proposal import _digest
from synora.vocabulary_discovery import _payload,_decode_diagnostic,NAME
from synora.scope_vocabulary import ScopeVocabulary,UnknownScope
from synora.store import encode

AT="2026-12-03T12:00:00+08:00"
BASE={"notices":{"audience":{"aliases":[],"values":{"member":[],"guest":[]}},
                  "channel":{"aliases":[],"values":{"email":[],"portal":[]}},
                  "purpose":{"aliases":[],"values":{"review":[],"release":[]}}}}
def make(i,observation,dim,val,text,kind,cd,cv,quote,reason):
    data={"observation":observation,"claims":[{"key":"notice-format","topic":"notices",
        "text":text,"epistemic":"stated","conditions":{dim:val},"from":AT,"until":None}],
        "unknown":[{"topic":"notices","dimension":dim,"value":val}],
        "vocabulary":deepcopy(BASE)}
    return {"id":i,"data":data,"reference":{"kind":kind,"canonical_dimension":cd,
        "canonical_value":cv,"quote":quote,"rationale":reason}}

def cases():
    return [
        make("D01","通知系统的送达途径（delivery）与原有渠道（channel）字段完全等价，使用相同取值。以后邮件通知使用纯文本。",
            "delivery","email","邮件通知使用纯文本。","dimension_alias","channel","email",
            "送达途径（delivery）与原有渠道（channel）字段完全等价","明确等价且取值已存在。"),
        make("D02","通知对象新增志愿者（volunteer），与会员和访客分别管理。志愿者通知使用简版。",
            "audience","volunteer","志愿者通知使用简版。","new_value","audience","volunteer",
            "新增志愿者（volunteer），与会员和访客分别管理","独立类别，不是已有值的别名。"),
        make("D03","标记为协作类（partner）的通知暂定使用短标题，但协作类属于会员、访客还是独立对象，目前没有定义。",
            "audience","partner","协作类通知使用短标题。","uncertain","","","",
            "用户明确未定义类别关系，保留不确定。"),
        make("D04","通知的门户（portal）与站内页（in_site）在本项目中是同一个渠道的两个名称，不作区分。以后站内页通知使用卡片样式。",
            "channel","in_site","站内页通知使用卡片样式。","value_alias","channel","portal",
            "门户（portal）与站内页（in_site）在本项目中是同一个渠道的两个名称","本项目内明确值别名。"),
    ]

def plan():
    rows=[]
    for c in cases():
        p=_payload(c["data"])
        rows.append({"id":c["id"],"request":p,"request_sha256":_digest(p)})
    return {"mode":"detached_discovery_diagnostics","model":"deepseek-flash",
            "max_calls":len(rows),"max_output_tokens_per_call":512,"requests":rows}

def references():
    return {c["id"]:c["reference"] for c in cases()}

def preflight():
    p=plan();refs=references();rows=[]
    for c,r in zip(cases(),p["requests"]):
        data=c["data"];q=r["request"];ref=c["reference"]
        assert json.loads(q["messages"][1]["content"])==data
        assert set(data)=={"observation","claims","unknown","vocabulary"}
        assert q["max_tokens"]==512 and q["thinking"] is False and q["temperature"]==0.1
        assert q["tools"][0]["function"]["strict"] is True
        assert q["tool_choice"]["function"]["name"]==NAME
        assert _digest(q)==r["request_sha256"]
        u=data["unknown"][0];v=ScopeVocabulary(data["vocabulary"])
        try:v.normalize(u["topic"],{u["dimension"]:u["value"]})
        except UnknownScope:pass
        else:raise AssertionError("pair already mapped")
        raw={"choices":[{"finish_reason":"tool_calls","message":{"content":None,
              "tool_calls":[{"type":"function","id":"synthetic-reference","function":
                  {"name":NAME,"arguments":encode({"items":[{**u,**ref}]})}}]}}]}
        result,diagnostic=_decode_diagnostic(raw,data)
        assert diagnostic is None
        expected="uncertain" if ref["kind"]=="uncertain" else "candidate"
        assert result["status"]==expected
        if expected=="candidate":
            new=ScopeVocabulary(result["spec"])
            assert new.normalize(u["topic"],{u["dimension"]:u["value"]})=={ref["canonical_dimension"]:ref["canonical_value"]}
            for t,dims in data["vocabulary"].items():
                for dim,rule in dims.items():
                    for value in rule["values"]:
                        assert new.normalize(t,{dim:value})==v.normalize(t,{dim:value})
        else:assert result["spec"]==data["vocabulary"]
        rows.append({"id":c["id"],"request_sha256":r["request_sha256"],"reference_expressible":True})
    return {"mode":"offline_reference_only","plan_sha256":_digest(p),
        "reference_sha256":_digest(refs),"rows":rows,"paid_calls":0,"applied":False}

if __name__=="__main__":print(encode(preflight()))

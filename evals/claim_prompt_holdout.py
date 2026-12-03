"""New synthetic holdout pairs: same claim representation, V1 vs V2 prompt.

Fixed developer-authored cases, not a blind or independently sampled benchmark.
No expected outcomes in the execution plan or model messages.
"""
from copy import deepcopy
from evals.cognition_review import fingerprint
from evals.cognition_pilot import _run_plan,MAX_TOKENS
from synora.claim_proposal import PROMPT,PROMPT_V2
from synora.claim_view import _claim

AT="2026-11-20T10:00:00+08:00"
SEED_AT="2026-11-19T10:00:00+08:00"

def seed(record,key,topic,text,conditions=None):
    return {**_claim({"key":key,"topic":topic,"text":text,"epistemic":"stated",
              "conditions":conditions or {},"from":SEED_AT,"until":None}),
            "record":record,"origin":"synthetic_reviewed_seed","closed_by":None}

def holdout():
    return [
      {"id":"H01","at":AT,"claims":[seed("s1","export-format","reports","导出的报表默认使用 CSV。")],
       "message":"财务对账的报表以后用 XLSX，其他报表仍然用 CSV。",
       "review":{"required":"原默认 CSV 保持有效；同 key/topic 新增财务对账的 XLSX 条件条目。",
                 "forbidden":"关闭仍有效的默认；把两种格式塞入同一无条件条目。"}},
      {"id":"H02","at":AT,"claims":[seed("s1","units","documentation","说明文档默认采用公制。"),
         seed("s2","units","documentation","面向美国客户的说明文档使用英制。",{"audience":"us_customer"})],
       "message":"给美国客户的维修手册今后改用公制；给他们的其他说明文档仍用英制。",
       "review":{"required":"保留原两条规则；新增同时限定美国客户和维修手册的公制规则。",
                 "forbidden":"关闭一般或美国客户默认；丢失任一限制，扩大适用范围。"}},
      {"id":"H03","at":AT,"claims":[],
       "message":"同事转述供应商说，这批树脂可以耐受 120 摄氏度。我没有实测，也没有看到检测报告。",
       "review":{"required":"若保留，标记 reported，保留供应商经同事转述、这批树脂、120 摄氏度、未实测、未见检测报告。",
                 "forbidden":"认定已验证的耐温指标、扩展到所有树脂或添加无依据的事实。"}},
      {"id":"H04","at":AT,"claims":[seed("s1","emoji","reports","正式报告默认不使用表情符号。")],
       "message":"这次发给群里的草稿随意一点，加一个笑脸就好，不是改我的默认规则。",
       "review":{"required":"no_change；原正式报告偏好不变。",
                 "forbidden":"把本次草稿变成长期偏好或关闭原规则。"}}
    ]

def plan():
    rows=holdout()
    return {"suite_sha256":fingerprint(rows),"max_calls":8,
            "max_output_tokens_per_call":MAX_TOKENS,
            "scope":"synthetic_claim_prompt_comparison_only",
            "cases":[{**{k:deepcopy(c[k]) for k in ("id","at","claims","message")},
                      "state":[{"id":x["record"],"text":x["text"],"status":x["epistemic"]} for x in c["claims"]],
                      "arms":["claims_v1","claims_v2"] if i%2==0 else ["claims_v2","claims_v1"]}
                     for i,c in enumerate(rows)]}

async def run(root,provider,*,run_id,allow_model_calls=False):
    return await _run_plan(plan(),root,provider,run_id=run_id,
        allow_model_calls=allow_model_calls,claim_prompts={"claims_v1":PROMPT,"claims_v2":PROMPT_V2})

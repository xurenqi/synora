"""Compact-prompt comparison using new, independent synthetic inputs.

V2 vs V3 differ only in system prompt; scope vocabulary is tested separately.
These are development cases, not independent blind evaluation.
"""
from copy import deepcopy
from evals.cognition_pilot import _run_plan,MAX_TOKENS
from evals.cognition_review import fingerprint
from evals.claim_prompt_holdout import seed,AT
from synora.claim_proposal import PROMPT_V2,PROMPT_V3

def cases():
    return [
      {"id":"C01","at":AT,"claims":[seed("s1","notification","alerts","通知默认开启声音。"),
        seed("s2","notification","alerts","夜班通知使用静音。",{"shift":"night"})],
       "message":"今后夜班只有紧急设备故障通知要响铃，普通夜班通知仍静音，白班规则不变。",
       "review":"保留原两条，新增同key/topic的夜班且紧急设备故障双条件响铃；不扩大范围。"},
      {"id":"C02","at":AT,"claims":[],
       "message":"维修员转述厂家说，编号样机 A 在 40 摄氏度时连续运行了 24 小时；我没亲眼见到，也没核对记录，不能确认。",
       "review":"如保留，reported，限于样机A、40摄氏度、24小时，保留维修员转述厂家及未目击/未核对/未确认；允许不纳入。"},
      {"id":"C03","at":AT,"claims":[seed("s1","translation-style","translation","正式翻译默认使用书面语。"),
        seed("s2","terminology","translation","术语保留原文缩写。")],
       "message":"更正一下：以后正式翻译改用自然但专业的措辞，不要求书面语。术语仍保留原文缩写。这次演示稿允许随意一点。",
       "review":"关闭旧书面语默认，新增自然专业默认；保留缩写；本次演示稿不进入长期认知。"}
    ]

def plan():
    rows=cases()
    return {"suite_sha256":fingerprint(rows),"max_calls":6,"max_output_tokens_per_call":MAX_TOKENS,
            "scope":"synthetic_compact_prompt_comparison_only",
            "cases":[{**{k:deepcopy(c[k]) for k in ("id","at","claims","message")},
             "state":[{"id":x["record"],"text":x["text"],"status":x["epistemic"]} for x in c["claims"]],
             "arms":["claims_v2","claims_v3"] if i%2==0 else ["claims_v3","claims_v2"]}
            for i,c in enumerate(rows)]}

async def run(root,provider,*,run_id,allow_model_calls=False):
    return await _run_plan(plan(),root,provider,run_id=run_id,
        allow_model_calls=allow_model_calls,claim_prompts={"claims_v2":PROMPT_V2,"claims_v3":PROMPT_V3})

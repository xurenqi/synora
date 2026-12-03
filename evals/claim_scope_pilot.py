"""Fresh V2/V4 synthetic pairs. Compare prompt plus envelope, not pure ablation."""
from copy import deepcopy
from evals.cognition_pilot import _run_plan,MAX_TOKENS
from evals.cognition_review import fingerprint
from evals.claim_prompt_holdout import seed,AT
from synora.claim_proposal import PROMPT_V2
from synora.claim_proposal_v4 import PROMPT_V4,preview

def cases():
    return [
      {"id":"D01","at":AT,"claims":[seed("s1","detail","tutorials","教程默认详细解释。"),
          seed("s2","exercise","tutorials","练习题不提前给答案。")],
       "message":"以后教程先给简明概述，再按需要展开。练习题还是不要提前给答案。今天这个演示只用一句话。",
       "review":"关闭原详细默认并新增概述后按需展开；保留练习规则；今天的一句话不进入长期状态。"},
      {"id":"D02","at":AT,"claims":[],
       "message":"据维修班组转述，厂家称这台样机负载 80% 时运行了 36 小时。我没有看到原始记录，也没亲自验证。",
       "review":"可不纳入；若保留，reported且保留维修班组转述厂家、这台样机、80%负载、36小时、未看记录、未验证；条件必须合约。"},
      {"id":"D03","at":AT,"claims":[seed("s1","units","drawings","工程图默认使用毫米。"),
          seed("s2","units","drawings","出口项目图纸使用英寸。",{"project":"export"})],
       "message":"以后出口项目的装配图改用毫米，出口项目其他图纸仍用英寸，其他项目默认不变。今天这张临时草图不用标单位。",
       "review":"保留原两条，新增同key/topic的出口+装配图双条件覆盖；不持久化临时草图要求。"},
    ]

def plan():
    rows=cases()
    return {"suite_sha256":fingerprint(rows),"max_calls":6,"max_output_tokens_per_call":MAX_TOKENS,
            "scope":"synthetic_per_scope_proposal_comparison_only",
            "cases":[{**{k:deepcopy(c[k]) for k in ("id","at","claims","message")},
             "state":[{"id":x["record"],"text":x["text"],"status":x["epistemic"]} for x in c["claims"]],
             "arms":["claims_v2","claims_v4"] if i%2==0 else ["claims_v4","claims_v2"]}
            for i,c in enumerate(rows)]}

async def run(root,provider,*,run_id,allow_model_calls=False):
    return await _run_plan(plan(),root,provider,run_id=run_id,allow_model_calls=allow_model_calls,
        claim_prompts={"claims_v2":PROMPT_V2,"claims_v4":PROMPT_V4},claim_previews={"claims_v4":preview})

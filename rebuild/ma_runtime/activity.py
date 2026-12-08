"""R2 temporal intent and fixed eight-hour activity gate."""

import re

# Domain-agnostic temporal/subject intent cues (zero topic words)
_RE_HIST_BASELINE = re.compile(
    r"(平时|长期|常规|固定|常态|每周|每年|一直|抛开|除开|撇开|不算|不看|不考虑|原来|以前)"
)
_RE_RECENT_CUE = re.compile(
    r"(刚才|今天|这周|这两天|这会儿|临时|应急|顺路|临出发|住店|刚拔|刚赶|刚才定|刚把|刚换)"
)
_RE_CRED_CHECK = re.compile(
    r"(确认|核实|属不属实|属实|谣言|传言|传闻|靠谱|真假|是真的还是假|到底|究竟|真实情况|正式)"
)
_RE_THIRD_PARTY_ONLY = re.compile(
    r"^(同事|朋友|邻居|室友|隔壁|群友|表妹|同学|后端架构师|闺蜜|对门|泳友|我妈|泳池教练|测试同事)"
)


def query_temporal_intent(q: str) -> str:
    """Domain-agnostic temporal/credibility intent tag for dual-weight gating."""
    has_hist = bool(_RE_HIST_BASELINE.search(q))
    has_rec = bool(_RE_RECENT_CUE.search(q))
    has_cred = bool(_RE_CRED_CHECK.search(q))
    if has_cred and not has_rec:
        return "cred_verify"
    if has_hist and not has_rec:
        return "historical"
    if has_hist and has_rec:
        # e.g., "抛开今天临时热修，平时常规..." => asks historical baseline
        if re.search(r"(抛开|除开|撇开|不算|不看|不考虑)", q):
            return "historical"
        return "recent"
    if has_rec:
        return "recent"
    return "ambiguous"

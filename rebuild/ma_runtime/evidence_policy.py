"""Opt-in shadow evidence policy over existing owner-scoped MA history.

Do not mutate candidate lists or calibrated ACE decisions. The lexical value
support rules are frozen from the 2026-12-10 research experiment; a value of
the right type is not necessarily about the requested entity. No automatic
identity binding, relation promotion, new memory reads, or model calls.
"""
import re
import math

SLOTS=[
 ("serial",r"序列号|车架编号|编号",r"(?:序列号|车架编号|编号)(?:为|是|：|:)\s*[A-Za-z0-9-]{3,}"),
 ("model",r"型号",r"型号(?:为|是|：|:)\s*[A-Za-z0-9-]{2,}"),
 ("brand",r"品牌|牌子",r"(?:品牌|牌子)(?:为|是|：|:)\s*[^，。？?]{1,20}"),
 ("payment",r"付钱|付款|支付方式|怎么支付",r"(?:微信|支付宝|现金|银行卡|信用卡|刷卡|转账)(?:支付|付款|付钱|结账)?"),
 ("money",r"多少钱|多少元|价格|车费",r"(?:\d+(?:\.\d+)?|[零一二三四五六七八九十百千万两]+)\s*(?:元|块钱|人民币|美元)"),
 ("station",r"哪个地铁站|哪[一]?站|哪站下",r"(?:在|从)[^，。！？?]{1,15}站(?:下车|出站)"),
 ("line",r"哪条地铁线|几号线|哪[一]?条线路",r"(?:地铁|轨道交通)?\s*(?:\d+|[一二三四五六七八九十]+)号线"),
 ("color",r"颜色|什么色",r"(?:红|橙|黄|绿|青|蓝|紫|黑|白|灰|银|粉|棕|米|褐)色"),
 ("reason",r"为什么|什么原因|为何",r"因为[^，。！？?]{2,60}|原因(?:是|为)[^，。！？?]{2,60}|由于[^，。！？?]{2,60}"),
 ("giver",r"谁送的|谁给的|谁赠送",r"(?:是|由)[^，。！？?]{1,15}(?:送|赠送|给)的"),
 ("street",r"哪条街|哪[一]?条路",r"在[^，。！？?]{1,20}(?:路|街|巷|大道)(?:上|旁|号|，|。)"),
 ("shop",r"哪家(?:咖啡店|店|商店|餐厅)|在哪里买",r"(?:在|从)[^，。！？?]{1,20}(?:咖啡馆|咖啡店|商店|店|超市|商城|市场)(?:买|购|订)"),
 ("clock",r"几点|什么时刻",r"(?:\d{1,2}|[一二三四五六七八九十两]+)点(?:\d{1,2}分|半)?|\d{1,2}:\d{2}"),
 ("date",r"哪一天|哪天|什么日期",r"(?:\d{4}年)?\d{1,2}月\d{1,2}[日号]|\d{4}-\d{2}-\d{2}"),
 ("duration",r"多长时间|多久|耗时",r"(?:\d+(?:\.\d+)?|[一二三四五六七八九十两]+)\s*(?:分钟|小时|秒钟)"),
 ("count",r"有几个|有多少个|多少件",r"(?:\d+|[一二三四五六七八九十两]+)(?:个|件|台|把|支)"),
 ("storage",r"停在哪里|放在哪里|存放在哪",r"(?:放在|停在|存放在)[^，。！？?]{1,30}"),
]
def request_slots(q):
 return [(name,a) for name,p,a in SLOTS if re.search(p,q)]
def supports(q,body,slots):
 # Refuse question/explicit uncertainty as positive support; no promotion.
 if re.search(r"不知道|不清楚|未记录|未登记|猜测|可能|据说|传闻|[？?]",body):return False
 return all(re.search(a,body) for _,a in slots)


def evaluate(query, ranked, rows, legacy, *, literal=False, conflict="unknown", limit=3):
    """Return hypothetical source refs, never new trusted facts.

    All inputs are the already-scoped, visibility-filtered production snapshot.
    Caller must still revalidate sources at use time. Output is shadow-only.
    Preserve correction/verbatim decisions and unknown request types.
    """
    if type(limit) is not int or not 1 <= limit <= 4:
        raise ValueError("budget")
    by_id = {r["id"]: r["text"] for r in rows}
    legacy_refs = tuple(c["ref"] for c in legacy)
    slots = request_slots(query)
    result = dict(policy="slot-support-shadow-v1", slots=tuple(name for name,_ in slots),
                  refs=legacy_refs, legacy_refs=legacy_refs, state="legacy", query_plan_verified=False)
    if literal or conflict not in ("unknown","not_applicable") or any(c.get("origin")=="correction" for c in legacy):
        result["state"]="protected_evidence"
        return result
    if not slots:
        return result
    # Existing R1/joint rank after all normal history filtering. A candidate
    # from outside this list cannot enter the policy. Source fidelity checked
    # against the scoped original snapshot, never against generated summaries.
    pool=[]
    seen=set()
    for c in ranked[:8]:
        ref=c["id"]
        if ref in seen or ref not in by_id or by_id[ref]!=c["text"]:
            continue
        seen.add(ref)
        if not ref.endswith(":user") or c.get("cand_is_question") or c.get("is_ack") or c.get("subj_mismatch"):
            continue
        sim=float(c["bge_dense"])
        if not math.isfinite(sim):
            continue
        pool.append((ref,c,sim))
    best=max((s for _,_,s in pool),default=0.0)
    selected=[ref for ref,c,s in pool
              if s>=max(.60,best-.08) and supports(query,c["text"],slots)][:limit]
    result.update(refs=tuple(selected),state="support_candidate" if selected else "no_slot_support")
    return result

def diagnostics(result):
    # Aggregate-only, no refs, query text, values or quotes.
    before=set(result["legacy_refs"]);after=set(result["refs"])
    return dict(policy=result["policy"],state=result["state"],slots=list(result["slots"]),
                before=len(before),after=len(after),retained=len(before&after),
                proposed_added=len(after-before),proposed_removed=len(before-after),
                query_plan_verified=False)

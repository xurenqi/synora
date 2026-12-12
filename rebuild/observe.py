"""Read-only, owner-scoped projection of already recorded chat activity.

Short snapshot requests work with synchronous WSGI workers. No inference,
long-lived connections, raw provider reasoning, credentials or tool payloads.
"""
from __future__ import annotations
import json
import math
from synora.calls import normalize_usage, reasoning_usage

SLOTS={
    "rebuild-chat":"初次生成",
    "rebuild-cognition-preflight":"前置认知",
    "rebuild-cognition-judge":"后置判决",
    "rebuild-cognition-classify":"语义识别",
    "rebuild-cognition-plan":"需求判断",
    "rebuild-cognition-review":"结果整理",
    "rebuild-cognition-followup-1":"历史追查 1",
    "rebuild-cognition-followup-2":"历史追查 2",
    "rebuild-cognition-followup-tools-1":"追加查询规划 1",
    "rebuild-cognition-followup-tools-2":"追加查询规划 2",
    "rebuild-chat-final":"最终表达",
    "rebuild-cognition-final-classify":"表达识别",
    "rebuild-feedback":"认知更新",
}
EVENTS={
    "rebuild.ace.fallback":("ACE 降级","reason"),
    "rebuild.cognition.summary":("认知摘要","summary"),
    "rebuild.cognition.request":("信息需求","need"),
    "rebuild.cognition.lookup":("开始查询","tool"),
    "rebuild.cognition.lookup.finished":("查询结束","tool"),
    "rebuild.cognition.lookup.rejected":("查询未执行","reason"),
    "rebuild.cognition.observed":("取得查询结果", "tool"),
    "rebuild.cognition.result":("查询整理结果","context"),
}
SOURCE_LABELS={"auto":"网页搜索","weather":"Open-Meteo 天气","exa":"Exa 网页搜索","searxng":"SearXNG 网页搜索","brave":"Brave 网页搜索","github":"GitHub","wikipedia":"维基百科","news":"新闻搜索","fflogs":"FF Logs","stocks":"行情查询","bangumi":"Bangumi","xivapi":"FF14 资料","musicbrainz":"音乐资料","bilibili":"B站索引"}
REASONS={"session_expired":"MCP 会话失效","busy":"查询服务繁忙","no_results":"未找到结果","tool_error":"工具异常","timeout":"查询超时","dns_error":"DNS 解析失败","tls_error":"TLS 验证失败","connection_error":"连接失败","robots_denied":"站点规则限制","cooldown":"服务暂时冷却","resource_denied":"资源不允许","resource_limit":"资源额度不足","worker_error":"浏览器错误","worker_incomplete":"浏览器未返回完整结果","deadline":"达到时限","no_static_text":"无可读正文","not_configured":"查询服务未配置或未开放","web_disabled":"联网未开启","invalid_arguments":"参数无效","selection_invalid":"工具选择未通过校验（未执行）","usage":"命令格式不完整","hidden":"角色排名已隐藏","not_found":"未找到角色","auth_failed":"授权失败","api_error":"接口查询错误","invalid_response":"响应不可用","unavailable":"查询不可用","unexpected_content_type":"响应格式不支持","read_error":"读取失败"}
HTTP_REASONS={401:"未获授权",403:"访问被拒绝",404:"资源不存在",408:"请求超时",429:"请求过多，已限流",500:"服务内部错误",502:"上游服务错误",503:"服务暂不可用",504:"上游超时"}

def reason_label(reason):
    if not isinstance(reason,str):return "未取得资料"
    if reason in REASONS:return REASONS[reason]
    if reason.startswith("http_") and len(reason)==8 and reason[5:].isdigit():
        code=int(reason[5:])
        return HTTP_REASONS.get(code,"HTTP 请求失败")+"（HTTP "+str(code)+"）"
    return "未取得资料"

def tool_label(name,source=None,*,public=False):
    if name=="public_web_search" and isinstance(source,str) and source in SOURCE_LABELS:
        if public:
            return "查询天气" if source=="weather" else "搜索公开网络"
        return SOURCE_LABELS[source]
    return _PUBLIC_TOOLS.get(name,"查询相关信息")

def obj(raw):
    try:
        value=json.loads(raw or "{}")
        return value if isinstance(value,dict) else {}
    except (ValueError,TypeError):
        return {}

def clip(value,limit=1000):
    return value[:limit] if isinstance(value,str) else None

def sum_usage(usages):
    # An unreported value remains unknown, including within a model group.
    def total(key):
        vals=[u[key] for u in usages]
        return sum(vals) if vals and all(v is not None for v in vals) else None
    totals={k:total(k) for k in ("input_tokens","output_tokens","total_tokens","cache_hit_tokens","cache_miss_tokens")}
    inputs,hit=totals["input_tokens"],totals["cache_hit_tokens"]
    totals["cache_hit_ratio"]=hit/inputs if inputs and hit is not None else None
    return totals

def thinking_summaries(db,owner,session,event_ids):
    """Project recorded thinking-mode activity, never provider reasoning text."""
    if not event_ids:return {}
    if len(event_ids)>100:raise ValueError("bounded history page required")
    marks=",".join("?" for _ in event_ids)
    rows=db.execute("""SELECT c.event_seq,c.slot,
            CASE WHEN json_valid(c.result) THEN json_extract(c.result,'$.thinking_mode') END AS mode,
            CASE WHEN json_valid(c.result) THEN json_extract(c.result,'$.usage') END AS usage,
            timing.elapsed
        FROM rebuild_turns t JOIN rebuild_sessions s ON s.id=t.session
        JOIN events e ON e.seq=t.event
        JOIN model_calls c ON c.event_seq=t.event AND c.provider=t.provider
        LEFT JOIN model_call_timing timing ON timing.event_seq=c.event_seq
            AND timing.provider=c.provider AND timing.slot=c.slot
        WHERE s.owner=? AND e.actor=? AND t.session=? AND t.state='done'
            AND t.provider='DeepSeek' AND c.status='done'
            AND c.slot IN ('rebuild-chat','rebuild-chat-final')
            AND t.event IN ("""+marks+")",(owner,owner,session,*event_ids)).fetchall()
    groups={}
    for r in rows:
        if r["mode"]!="enabled":continue
        groups.setdefault(r["event_seq"],[]).append(r)
    result={}
    for event,calls in groups.items():
        tokens=[reasoning_usage(obj(r["usage"])) for r in calls]
        times=[r["elapsed"] for r in calls]
        elapsed=sum(times) if all(type(n) in (int,float) and math.isfinite(n) and n>=0 for n in times) else None
        result[event]={"source":"recorded_activity","model_calls":len(calls),
            "reasoning_tokens":sum(tokens) if all(n is not None for n in tokens) else None,
            "model_elapsed":round(elapsed,3) if elapsed is not None else None}
    return result

def snapshot(chat,owner,session,turn):
    with chat.store.transaction(write=False) as db:
        chat._owner(db,owner,session)
        row=db.execute("""SELECT t.*,e.payload,e.created AS assembled_at
            FROM rebuild_turns t JOIN events e ON e.seq=t.event
            WHERE t.id=? AND t.session=? AND e.actor=?""",(turn,session,owner)).fetchone()
        if row is None:
            # A live POST may not yet have committed the turn.
            return {"state":"not_started","turn":turn,"stages":[]}
        evidence=obj(row["payload"])
        event=row["event"]
        calls=db.execute("""SELECT c.provider,c.model,c.slot,c.status,c.created,c.result,
            timing.finished,timing.elapsed FROM model_calls c
            LEFT JOIN model_call_timing timing ON timing.event_seq=c.event_seq
                AND timing.provider=c.provider AND timing.slot=c.slot
            WHERE c.event_seq=? ORDER BY c.created,c.slot""",(event,)).fetchall()
        stages=[]
        usages=[]
        model_usages={}
        prepared={}
        for r in db.execute("""SELECT payload FROM events WHERE actor=?
            AND topic='rebuild.cognition.prompt.used' AND json_extract(payload,'$.chat_event')=?
            ORDER BY seq""",(owner,event)):
            p=obj(r["payload"])
            key=(p.get("provider"),p.get("slot"))
            if key not in prepared and isinstance(p.get("instruction"),str):
                prepared[key]={"instruction":p["instruction"],"context":p.get("context")}
        for c in calls:
            if c["slot"] not in SLOTS:
                continue
            receipt=obj(c["result"])
            usage=normalize_usage(receipt.get("usage"))
            usages.append(usage)
            model_usages.setdefault((c["provider"],c["model"]),[]).append(usage)
            stages.append({"kind":"model","key":c["provider"]+":"+c["slot"],
                "label":SLOTS[c["slot"]],"provider":c["provider"],"model":c["model"],"status":c["status"],
                "started":c["created"],"finished":c["finished"],"elapsed":c["elapsed"],"usage":usage,
                "thinking_mode":receipt.get("thinking_mode") if receipt.get("thinking_mode") in ("enabled","disabled") else None,
                "reasoning_tokens":reasoning_usage(receipt.get("usage")),
                "cognition_prompt":prepared.get((c["provider"],c["slot"]))})
        # Filter by both the owner and the exact parent event. Only project known fields.
        events=db.execute("""SELECT seq,topic,payload,created FROM events
            WHERE actor=? AND topic IN (
              'rebuild.cognition.summary','rebuild.cognition.request','rebuild.cognition.lookup',
              'rebuild.cognition.observed','rebuild.cognition.lookup.finished','rebuild.cognition.lookup.rejected','rebuild.cognition.result','rebuild.ace.fallback','rebuild.chat.completed',
              'rebuild.chat.recovered')
              AND (json_extract(payload,'$.chat_event')=? OR
                   (topic='rebuild.chat.recovered' AND json_extract(payload,'$.turn')=?))
            ORDER BY seq LIMIT 100""",(owner,event,turn)).fetchall()
        finished=None
        for e in events:
            data=obj(e["payload"])
            if e["topic"] in ("rebuild.chat.completed","rebuild.chat.recovered"):
                finished=e["created"]
                continue
            if e["topic"]=="rebuild.cognition.lookup.finished":
                name=data.get("tool")
                status=data.get("status")
                elapsed=data.get("elapsed_ms")
                if name not in _PUBLIC_TOOLS or status not in ("selected","unavailable"):continue
                duration=f" · {elapsed/1000:.2f} 秒" if type(elapsed) is int and 0<=elapsed<=120000 else ""
                requested=data.get("source")
                actual=data.get("actual_source")
                display=tool_label(name,actual if isinstance(actual,str) and actual in SOURCE_LABELS else requested)
                reason=reason_label(data.get("reason")) if status=="unavailable" else ""
                attempts=[]
                for attempt in data.get("source_attempts",[])[:2] if isinstance(data.get("source_attempts"),list) else []:
                    if not isinstance(attempt,dict) or not isinstance(attempt.get("source"),str) or attempt.get("source") not in SOURCE_LABELS or attempt.get("status") not in ("selected","unavailable"):continue
                    message=SOURCE_LABELS[attempt["source"]]+" · "+("成功" if attempt["status"]=="selected" else "失败："+reason_label(attempt.get("reason")))
                    ms=attempt.get("elapsed_ms")
                    if type(ms) is int and 0<=ms<=120000:message+=f" · {ms/1000:.2f} 秒"
                    attempts.append(message)
                fallback=len(attempts)>1
                detail=display+" · "+("成功" if status=="selected" else "失败："+reason)+duration
                if attempts:detail+="\n"+"\n".join(attempts)
                if status=="selected" and type(data.get("result_chars")) is int:
                    detail+="\n返回 "+str(data["result_chars"])+" 字符"
                    if type(data.get("result_count")) is int:detail+=" · "+str(data["result_count"])+" 条结果"
                public_status=("已完成（天气接口失败，已使用网页查询）" if fallback else "已完成") if status=="selected" else "未取得资料："+reason
                stages.append({"kind":"event","key":str(e["seq"]),"label":"查询结束","started":e["created"],
                    "detail":detail,"tool":name,"status":status,"elapsed":elapsed/1000 if type(elapsed) is int else None,
                    "lookup_id":data.get("lookup_id"),"public_label":tool_label(name,requested,public=True),"public_status":public_status})
                continue
            if e["topic"]=="rebuild.cognition.lookup.rejected":
                stages.append({"kind":"event","key":str(e["seq"]),"label":"查询未执行","started":e["created"],"detail":reason_label(data.get("reason")),"status":"unavailable"})
                continue
            if e["topic"]=="rebuild.cognition.lookup":
                name=data.get("tool")
                stages.append({"kind":"event","key":str(e["seq"]),"label":"开始查询","started":e["created"],
                    "detail":tool_label(name,data.get("source")),"tool":name,"lookup_id":e["seq"],
                    "public_label":tool_label(name,data.get("source"),public=True)})
                continue
            if e["topic"]=="rebuild.cognition.observed" and data.get("lookup_id") is not None:
                # The paired finish receipt carries the actual success/failure.
                continue
            if e["topic"] in EVENTS:
                label,field=EVENTS[e["topic"]]
                stages.append({"kind":"event","key":str(e["seq"]),"label":label,
                    "started":e["created"],"detail":clip(data.get(field)),
                    "status":clip(data.get("status"),60) if field=="context" else None})
        stages.sort(key=lambda s:s["started"])
        requested=evidence.get("requested_at")
        requested=requested if type(requested) in (int,float) else row["created"]
        totals=sum_usage(usages)
        if evidence.get("direct_tool")=="fflogs" and not calls and row["state"]=="done":
            totals={k:0 if k!="cache_hit_ratio" else None for k in totals}
        by_model=[{"provider":provider,"model":model,"call_count":len(group),"usage":sum_usage(group)}
                  for (provider,model),group in model_usages.items()]
        selection=evidence.get("selected_context_snapshot")
        context=clip(selection.get("body")) if isinstance(selection,dict) else None
        decision=db.execute("SELECT decision FROM rebuild_ace_dispatch WHERE owner=? AND turn=?",(owner,turn)).fetchone()
        operations=[dict(r) for r in db.execute("SELECT op,layer,state FROM rebuild_ace_memory_tasks WHERE owner=? AND session=? AND turn=? ORDER BY ordinal",(owner,session,turn))]
        return {"memory_operations":operations,"ace_dispatch":obj(decision["decision"]) if decision else None,"turn":turn,"state":row["state"],"answer":row["answer"] if row["state"]=="done" else None,
            "provider":"FF Logs" if evidence.get("direct_tool")=="fflogs" else row["provider"],"requested":requested,"assembled":row["assembled_at"],
            "finished":finished,"elapsed":max(0,finished-requested) if finished is not None else None,
            "stages":stages,"call_count":len(usages),"usage":totals,"usage_by_model":by_model,"selected_context":context}

# Public activity is a strict projection of recorded events, not model reasoning.
_PUBLIC_MODEL_LABELS = {
    "初次生成": "生成回复",
    "前置认知": "分析问题",
    "后置判决": "检查回答",
    "语义识别": "分析问题",
    "需求判断": "分析问题",
    "结果整理": "整理相关信息",
    "历史追查 1": "分析查询结果",
    "历史追查 2": "分析查询结果",
    "追加查询规划 1": "分析查询结果",
    "追加查询规划 2": "分析查询结果",
    "最终表达": "生成回复",
    "表达识别": "检查回答",
}
_PUBLIC_TOOLS = {"session_history": "查找相关对话", "current_time": "获取当前时间","public_web_search":"搜索公开网络","browser_navigate":"浏览公开网页","public_fetch":"读取公开网页","fflogs":"查询 FF Logs","memory_search":"检索相关记忆","ma_recall":"检索关联记忆"}
_PUBLIC_STATUS = {"pending": "进行中", "done": "已完成", "uncertain": "未确认","failed":"失败","error":"失败"}

def public_projection(full):
    steps = []
    paired = {}
    for stage in full.get("stages", []):
        kind, label = stage.get("kind"), stage.get("label")
        if kind == "model" and label in _PUBLIC_MODEL_LABELS:
            status = _PUBLIC_STATUS.get(stage.get("status"), "状态未知")
            steps.append({"label": _PUBLIC_MODEL_LABELS[label], "status": status})
        elif kind=="event" and label=="查询未执行":
            steps.append({"label":"查询未执行","status":"工具选择未通过校验"})
        elif kind=="event" and label=="查询整理结果" and stage.get("status") in ("invalid_arguments","not_selected","not_usable","result_too_large"):
            status={"invalid_arguments":"参数无效","not_selected":"未选取工具","not_usable":"资料不可用","result_too_large":"结果过大"}[stage["status"]]
            steps.append({"label":"查询整理","status":status})
        elif kind=="event" and label in ("开始查询","查询结束") and stage.get("lookup_id") is not None:
            key=stage["lookup_id"]
            status="进行中" if label=="开始查询" else stage.get("public_status","未取得资料")
            step={"label":stage.get("public_label","查询相关信息"),"status":status}
            if key in paired:
                paired[key].update(step)
            else:
                paired[key]=step
                steps.append(step)
        elif kind == "event" and label in ("开始查询", "取得查询结果","查询结束"):
            # Only recognized tool names influence fixed public labels.
            tool = _PUBLIC_TOOLS.get(stage.get("tool") or stage.get("detail"), "查询相关信息")
            status = "进行中" if label == "开始查询" else stage.get("public_status") or ("未取得资料" if stage.get("status")=="unavailable" else "已完成")
            if label == "查询结束" and status=="已完成" and any(s["label"]==tool and s["status"]=="已完成" for s in steps):continue
            if label != "开始查询":
                previous = next((s for s in reversed(steps)
                    if s["label"] == tool and s["status"] == "进行中"), None)
                if previous is not None:
                    previous["status"] = status
                    continue
            steps.append({"label": tool, "status": status})
    state = full["state"]
    return {"state": state, "answer": full.get("answer") if state == "done" else None,
            "elapsed": full.get("elapsed") if state == "done" else None,
            "steps": steps}

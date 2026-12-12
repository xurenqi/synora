"""Select at most one cognitive feedback call after a completed user turn."""
from __future__ import annotations
import json
from .feedback import SLOT, SELECTOR

MIN_INTERVAL = 3
NORMAL_INTERVAL = 12
LONG_PROMPT = 100


def _environment_properties(data):
    for block in data.get("state_snapshot",[]):
        if block.get("source")=="weather_model":
            props=block.get("properties",{})
            return props if "室外温度(℃)" in props else None
        if block.get("name")=="独立模拟环境":
            return block.get("properties",{})
    return None


def significant_change(previous, current):
    """Compare to the last delivered environment, not the previous sample."""
    a,b=_environment_properties(previous),_environment_properties(current)
    if b is None:
        return False
    if a is None:
        return True
    if (a.get("天气") in ("下雨","雷雨","下雪")) != (b.get("天气") in ("下雨","雷雨","下雪")):
        return True
    if (a.get("时段")=="夜晚") != (b.get("时段")=="夜晚"):
        return True
    for key,threshold in (("温度(℃)",3),("室外温度(℃)",3),("光照(0–100)",30)):
        x,y=a.get(key),b.get(key)
        if isinstance(x,(int,float)) and isinstance(y,(int,float)) and abs(x-y)>=threshold:
            return True
    return False


def last_delivered_environment(db,owner,selector=SELECTOR):
    rows=db.execute("""SELECT e.payload FROM model_calls c
        JOIN rebuild_turns t ON t.event=c.event_seq
        JOIN rebuild_sessions s ON s.id=t.session
        JOIN events e ON e.seq=t.event
        WHERE s.owner=? AND NOT EXISTS (SELECT 1 FROM rebuild_session_options so WHERE so.session=s.id AND so.deleted_at IS NOT NULL) AND c.slot=? AND c.provider=? AND c.status='done'
        AND t.state='done' ORDER BY c.event_seq DESC""",(owner,SLOT,selector))
    for row in rows:
        data=json.loads(row["payload"])
        if data.get("environment_update") is not False and _environment_properties(data) is not None:
            return data
    return {}


def _weather_phase(data):
    for block in data.get("state_snapshot",[]):
        if block.get("name")=="独立模拟环境":
            p=block["properties"]
            return (p.get("天气"),p.get("时段"))
    return None


def choose(db, owner, event, providers, reply_provider, prompt, observation):
    """Use durable attempts (including failures) to pace and alternate.

    Caller holds the owner's nonblocking automatic-feedback lock.
    No model inference is used to decide whether to call a model.
    """
    available=tuple(sorted(providers))
    if not available:
        return None
    rows=db.execute("""SELECT c.provider,c.event_seq,e.payload
        FROM model_calls c JOIN rebuild_turns t ON t.event=c.event_seq
        JOIN rebuild_sessions s ON s.id=t.session JOIN events e ON e.seq=t.event
        WHERE s.owner=? AND NOT EXISTS (SELECT 1 FROM rebuild_session_options so WHERE so.session=s.id AND so.deleted_at IS NOT NULL) AND c.slot=?
        ORDER BY c.event_seq DESC,c.created DESC""",(owner,SLOT))
    last={}
    latest=None
    for row in rows:
        if row["provider"] not in available:
            continue
        if latest is None:
            latest=row
        if row["provider"] in available:
            last.setdefault(row["provider"],row["event_seq"])
        if len(last)==len(available):
            break
    if latest is not None and latest["event_seq"]>=event:
        return None
    missing=[p for p in available if p not in last]
    if missing:
        return next((p for p in missing if p!=reply_provider),missing[0])
    count=db.execute("""SELECT COUNT(*) FROM rebuild_turns t JOIN rebuild_sessions s
        ON s.id=t.session WHERE s.owner=? AND NOT EXISTS (SELECT 1 FROM rebuild_session_options so WHERE so.session=s.id AND so.deleted_at IS NOT NULL) AND t.state='done'
        AND t.event>? AND t.event<=?""",(owner,latest["event_seq"],event)).fetchone()[0]
    if count < MIN_INTERVAL:
        return None
    old=json.loads(latest["payload"])
    changed=observation.get("environment_update",_weather_phase(old)!=_weather_phase(observation))
    notable=changed or bool(observation.get("recall_snapshot")) or len(prompt.strip())>=LONG_PROMPT
    if count<NORMAL_INTERVAL and not notable:
        return None
    return min(available,key=lambda p:(last[p],p==reply_provider,p))

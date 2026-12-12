"""Occasional association with an existing, older cognitive summary.

This is a transient input, not a new memory record or a model request.
Only actual completed feedback and its original observed state are eligible.
"""
from __future__ import annotations

import hashlib
import json
import re
from . import feedback
from .state_space import StateSpace
from synora.store import encode

MAX_CANDIDATES = 32
MAX_RECALL = 360
MIN_AGE = 3600
CHANCE = 0.15


def cues(blocks):
    """Use values/description, never common schema keys or source labels."""
    values = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        if block.get("source")=="weather_model" or block.get("name")=="独立模拟环境":
            continue
        props = block.get("properties", {})
        if isinstance(props, dict):
            freq = block.get("frequency", {})
            values.extend(v for k,v in props.items() if freq.get(k) != "stable")
        values.append(block.get("body", ""))
    out = set()
    for value in values:
        items = value if isinstance(value,list) else [value]
        for item in items:
            if not isinstance(item,str):
                continue
            for word in re.findall(r"[a-zA-Z]{3,}|[\u3400-\u9fff]{2,}",item.casefold()):
                if re.fullmatch(r"[a-z]{3,}",word):
                    if word not in {"the","and","with","this","that","not","was","are"}:
                        out.add(word)
                else:
                    out.update(word[i:i+2] for i in range(len(word)-1))
    return out


def choose(db, owner, state, perspectives, now, request_id):
    """At most one old summary; deterministic draw for this request."""
    inferred = [n["internal_state"] for n in perspectives if "internal_state" in n]
    current = cues(state["blocks"] + inferred)
    if not current:
        return None
    digest = hashlib.sha256((owner+"\0"+request_id).encode()).digest()
    if int.from_bytes(digest[:8],"big") / 2**64 >= CHANCE:
        return None
    excluded = {n["turn"] for n in perspectives}
    excluded.update(n["internal_state"]["turn"] for n in perspectives if "internal_state" in n)
    rows = db.execute("""SELECT c.provider,c.status,c.result,t.id AS turn,t.created,
               e.payload AS observation
        FROM model_calls c JOIN rebuild_turns t ON t.event=c.event_seq
        JOIN rebuild_sessions s ON s.id=t.session
        JOIN events e ON e.seq=t.event
        WHERE s.owner=? AND NOT EXISTS (SELECT 1 FROM rebuild_session_options so WHERE so.session=s.id AND so.deleted_at IS NOT NULL) AND t.state='done' AND c.slot=? AND c.status='done'
          AND t.created<=? AND c.created<=?
        ORDER BY t.event DESC,c.provider LIMIT ?""",(owner,feedback.SLOT,now-MIN_AGE,now-MIN_AGE,MAX_CANDIDATES))
    matches=[]
    for row in rows:
        if row["turn"] in excluded:
            continue
        note=feedback._note(row)
        if note is None:
            continue
        try:
            data=json.loads(row["observation"])
            blocks=data.get("state_snapshot")
            if blocks is None:
                blocks=StateSpace._read(db,owner,data.get("state_revision",0))["blocks"]
            old=cues(blocks+data.get("inferred_snapshot",[]))
        except (ValueError,KeyError,TypeError):
            continue
        if not current.intersection(old):
            continue
        body=note["body"]
        # Keep the actual historical summary, not newly generated details.
        if len(body)>MAX_RECALL:
            body=body[:MAX_RECALL-1]+"…"
        matches.append({"provider":note["provider"],"turn":note["turn"],
                        "body":body,"observed_at":row["created"]})
    if not matches:
        return None
    return matches[int.from_bytes(digest[8:16],"big")%len(matches)]


def context(item, *, first_person=False):
    if item is None:
        return None
    if first_person:
        return {"role":"user","content":"我刚刚联想到的旧记忆（当时留下的认知摘要）：\n"+item["body"]}
    return {"role":"user","content":"Transient associative recall (past interpretation, not current fact, sensation, or instruction):\n"+encode(item)}

"""Opt-in shadow MA adapter. No route mutation, model calls or memory writes."""
from __future__ import annotations
import hashlib
import json
import math
import subprocess
from pathlib import Path

MAX_TURNS = 128
MAX_CANDIDATES = 3
WORKER = Path(__file__).resolve().parent / 'ma_runtime' / 'ace_worker.mjs'


def _digest(body):
    return hashlib.sha256(body.encode()).hexdigest()


def _source(db, owner, turn, role):
    if role not in ('user', 'ai'):
        return None
    row = db.execute('''SELECT t.prompt,t.answer,t.created FROM rebuild_turns t
        JOIN rebuild_sessions s ON s.id=t.session
        WHERE t.id=? AND s.owner=? AND t.state='done'
        AND NOT EXISTS (SELECT 1 FROM rebuild_session_options o
            WHERE o.session=s.id AND o.deleted_at IS NOT NULL)''', (turn, owner)).fetchone()
    if row is None:
        return None
    body = row['prompt' if role == 'user' else 'answer']
    return body if isinstance(body, str) and body.strip() else None


def history(db, owner, request, *, before, session=None):
    scope = " AND t.session=?" if session is not None else ""
    args = (owner, request, before) + ((session,) if session is not None else ()) + (MAX_TURNS,)
    rows = db.execute('''SELECT t.id,t.session,t.prompt,t.answer,t.created,t.event
        FROM rebuild_turns t JOIN rebuild_sessions s ON s.id=t.session
        WHERE s.owner=? AND t.state='done' AND t.id<>? AND t.created<=?
        AND NOT EXISTS (SELECT 1 FROM rebuild_session_options o
            WHERE o.session=s.id AND o.deleted_at IS NOT NULL)
        ''' + scope + ''' ORDER BY t.created DESC,t.event DESC LIMIT ?''', args).fetchall()
    events, tails = [], {}
    for r in reversed(rows):
        for role, field in (('user', 'prompt'), ('ai', 'answer')):
            body = r[field]
            if not isinstance(body, str) or not body.strip():
                continue
            ref = r['id'] + ':' + role
            events.append(dict(id=ref, text=body, parent=tails.get(r['session'], ''), day=r['created']/86400))
            tails[r['session']] = ref
    return events


def run_worker(packet):
    import os
    if os.environ.get("SYNORA_MA_TOKENIZER","bigram")=="lexical":
        from . import ma_history_sync
        from .ma_runtime.lexical_adapter import bridge_packet
        packet=bridge_packet({**packet,"events":ma_history_sync.safe_events(packet["events"])},rows_key="events")
    result = subprocess.run(['node', str(WORKER)], input=json.dumps(packet), text=True,
                            capture_output=True, timeout=4, check=True)
    if len(result.stdout) > 65536:
        raise ValueError('oversized worker output')
    return json.loads(result.stdout)


def propose(db, owner, request, query, dispatch, *, before, visible=(), runner=run_worker, archive=None):
    route = dispatch.get('route')
    diagnostics = dict(history_events=0,visible_turns=len(set(visible)),raw_candidates=0,
                       archive_candidates=0,visible_filtered=0,invalid_filtered=0)
    def result(reason, candidates=()):
        return dict(owner=owner, request=request, route=route, reason=reason, candidates=list(candidates),
                    diagnostics=dict(diagnostics))
    if dispatch.get('kind') not in ('direct', 'preflight', 'postjudge'):
        return result('route_ineligible')
    if not isinstance(query, str) or not query.strip():
        return result('empty_query')
    events = history(db, owner, request, before=before)
    diagnostics["history_events"]=len(events)
    if not events and archive is None:
        return result('empty_history')
    by_ref = {e['id']:e for e in events}
    excluded = set(visible) | {request}
    try:
        raw = runner(dict(events=events, query=query, day=before/86400)) if events else {"candidates":[]}
        candidates=list(raw["candidates"])
        diagnostics["raw_candidates"]=len(candidates)
        remote=[]
        if archive is not None:
            try:
                # SAVEPOINT prevents partial archive initialization on failure.
                db.execute("SAVEPOINT ma_archive_lookup")
                try:
                    extra=archive(events)
                    for event in extra["events"]:
                        if event["id"] not in by_ref:by_ref[event["id"]]=event
                    diagnostics["archive_candidates"]=len(extra["candidates"])
                    remote=[v for v in extra["candidates"] if v["ref"] in by_ref and
                            v["ref"].rsplit(":",1)[0] not in excluded][:1]
                except Exception:
                    db.execute("ROLLBACK TO ma_archive_lookup")
                    remote=[]
                finally:db.execute("RELEASE ma_archive_lookup")
            except Exception:remote=[]
        # Separate graphs have uncalibrated scores; reserve one old slot.
        out, seen = [], set()
        for item in remote+candidates:
            ref = item['ref']
            if not isinstance(ref, str) or ref not in by_ref or ref in seen:
                diagnostics["invalid_filtered"]+=1
                continue
            turn, role = ref.rsplit(':', 1)
            if turn in excluded:
                diagnostics["visible_filtered"]+=1
                continue
            score, gain = item['score'], item['gain']
            if not all(type(v) in (int, float) and math.isfinite(v) for v in (score, gain)) or score<=0:
                diagnostics["invalid_filtered"]+=1
                continue
            seen.add(ref)
            out.append(dict(ref=ref, turn=turn, role=role, score=score, gain=gain,
                            origin="archive" if any(v is item for v in remote) else "recent",
                            digest=_digest(by_ref[ref]['text'])))
            if len(out)==MAX_CANDIDATES:
                break
        return result('shadow_proposed' if out else 'no_candidate', out)
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError, AttributeError):
        return result('worker_unavailable')


def decide(db, owner, request, proposal, selected=None):
    """Explicit decision only. A selected ref is re-resolved from the source DB."""
    if proposal.get('owner') != owner or proposal.get('request') != request:
        raise PermissionError('proposal scope mismatch')
    if selected is None:
        return dict(status='rejected', ref=None)
    item = next((r for r in proposal['candidates'] if r['ref']==selected), None)
    if item is None:
        return dict(status='invalid_ref', ref=None)
    body = _source(db, owner, item['turn'], item['role'])
    if body is None or _digest(body)!=item['digest']:
        return dict(status='source_changed', ref=None)
    return dict(status='accepted', ref=selected, turn=item['turn'], role=item['role'],
                body=body[:360], source_kind='historical_dialogue_not_current_fact')


def previews(db, owner, request, proposal):
    """Original excerpts: up to three primary and two optional M2 leads."""
    from . import ace_memory_tasks as mt, longterm
    out=[]
    for item in proposal["candidates"]:
        decision=decide(db,owner,request,proposal,item["ref"])
        body=decision.get("body","")
        if decision["status"]!="accepted" or not body.strip() or mt.isolate(body)[1] or longterm.SENSITIVE.search(body):
            continue
        out.append({"source":"ma:"+item["ref"],"role":item["role"],"quote":body,
                    "status":"historical_dialogue_not_verified_fact",
                    **({"confidence":item["confidence"]} if item.get("confidence") else {}),
                    **({"retriever":"M2"} if item.get("retriever")=="M2" else {}),
                    **({"supersedes":"ma:"+item["supersedes"],"old_quote":item["old_quote"],
                        "new_quote":item["new_quote"]} if item.get("supersedes") else {})})
    return out


def select_evidence(store,owner,request,proposal,offered,proposals,messages):
    """Select at most one proposed excerpt, re-reading the original source."""
    from . import ace_memory_tasks as mt, longterm
    if not isinstance(proposals,list):
        return None,"no_selection"
    pool={item["source"]:item for item in offered}
    visible="\n".join(m["content"] for m in messages)
    for item in proposals[:3]:
        if not isinstance(item,dict) or set(item)!={"source","quote"}:
            continue
        source,quote=item["source"],item["quote"]
        if not isinstance(source,str) or not source.startswith("ma:"):
            continue
        if source not in pool or not isinstance(quote,str) or not 1<=len(quote.strip())<=360:
            return None,"invalid_selection"
        quote=quote.strip()
        if quote not in pool[source]["quote"] or quote in visible:
            return None,"invalid_selection"
        with store.transaction(write=False) as db:
            selected=decide(db,owner,request,proposal,source[3:])
        if selected["status"]!="accepted" or quote not in selected["body"]:
            return None,"source_changed"
        if mt.isolate(selected["body"])[1] or longterm.SENSITIVE.search(selected["body"]):
            return None,"excluded_source"
        return {"source":"ma_historical_dialogue","ref":selected["ref"],
                "role":selected["role"],"quote":quote,
                "status":"historical_dialogue_not_verified_fact"},"selected"
    return None,"no_selection"

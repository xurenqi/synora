"""Opt-in shadow MA adapter. No route mutation, model calls or memory writes."""
from __future__ import annotations
import hashlib
import json
import math
import subprocess
from pathlib import Path

MAX_TURNS = 128
MAX_CANDIDATES = 3
WORKER = Path(__file__).resolve().parents[1] / 'experiments' / 'ma' / 'hybrid' / 'ace_worker.mjs'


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


def history(db, owner, request, *, before):
    rows = db.execute('''SELECT t.id,t.session,t.prompt,t.answer,t.created,t.event
        FROM rebuild_turns t JOIN rebuild_sessions s ON s.id=t.session
        WHERE s.owner=? AND t.state='done' AND t.id<>? AND t.created<=?
        AND NOT EXISTS (SELECT 1 FROM rebuild_session_options o
            WHERE o.session=s.id AND o.deleted_at IS NOT NULL)
        ORDER BY t.created DESC,t.event DESC LIMIT ?''', (owner, request, before, MAX_TURNS)).fetchall()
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
    result = subprocess.run(['node', str(WORKER)], input=json.dumps(packet), text=True,
                            capture_output=True, timeout=4, check=True)
    if len(result.stdout) > 65536:
        raise ValueError('oversized worker output')
    return json.loads(result.stdout)


def propose(db, owner, request, query, dispatch, *, before, visible=(), runner=run_worker):
    route = dispatch.get('route')
    def result(reason, candidates=()):
        return dict(owner=owner, request=request, route=route, reason=reason, candidates=list(candidates))
    if dispatch.get('kind') not in ('direct', 'preflight', 'postjudge'):
        return result('route_ineligible')
    if not isinstance(query, str) or not query.strip():
        return result('empty_query')
    events = history(db, owner, request, before=before)
    if not events:
        return result('empty_history')
    by_ref = {e['id']:e for e in events}
    excluded = set(visible) | {request}
    try:
        raw = runner(dict(events=events, query=query, day=before/86400))
        out, seen = [], set()
        for item in raw['candidates']:
            ref = item['ref']
            if not isinstance(ref, str) or ref not in by_ref or ref in seen:
                continue
            turn, role = ref.rsplit(':', 1)
            if turn in excluded:
                continue
            score, gain = item['score'], item['gain']
            if not all(type(v) in (int, float) and math.isfinite(v) for v in (score, gain)) or score<=0:
                continue
            seen.add(ref)
            out.append(dict(ref=ref, turn=turn, role=role, score=score, gain=gain,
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

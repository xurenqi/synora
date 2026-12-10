"""Bounded, read-only view of the existing recent MA transition graph.

No model calls, indexing, raw history export or synthetic activation.
The caller must supply the authenticated owner and a read transaction.
"""
import hashlib
import json
import math
import time

from . import ma_advisor, ma_history_sync, ma_persistent

MAX_NODES = 600
MAX_EDGES = 2400
MAX_ROWS = 256
MAX_PAIRS = MAX_ROWS * 32 * 32
MAX_LABEL = 80


def _empty(status):
    return dict(status=status, version=1, scope="recent_ma_transition_index",
                nodes=[], edges=[], memories=[], activation=[], activation_status="not_recorded")


def _number(x):
    return type(x) in (int, float) and math.isfinite(x)


def _label(x):
    return isinstance(x, str) and 0 < len(x) <= MAX_LABEL


def _weight(entry, day):
    if not isinstance(entry, list) or len(entry) != 2:
        raise ValueError("invalid decayed weight")
    mass, updated = entry
    if not _number(mass) or not _number(updated) or mass < 0 or not 0 <= updated <= day:
        raise ValueError("invalid decay parameters")
    return mass * 2 ** (-(day - updated) / 30)


def _id(label):
    return hashlib.sha256(label.encode()).hexdigest()


def project(snapshot, day, *, max_nodes=MAX_NODES, max_edges=MAX_EDGES):
    """Existing MA formula, with a fixed display scale of 0.7 (not per-view min/max)."""
    if not _number(day) or not 0 <= day or not 1 <= max_nodes <= MAX_NODES or not 1 <= max_edges <= MAX_EDGES:
        raise ValueError("invalid projection bounds")
    if snapshot.get("version") != 1:
        raise ValueError("unsupported index version")
    idx = snapshot["index"]
    df = dict(idx["df"])
    counts = dict(idx["count"])
    weighted = []
    pair_count = 0
    self_links = 0
    for source, pairs in idx["pairs"]:
        for target, entry in pairs:
            pair_count += 1
            if pair_count > MAX_PAIRS:
                raise ValueError("too many pairs")
            if source not in df or target not in df or source not in counts:
                raise ValueError("unbound pair")
            mass = _weight(entry, day)
            count = _weight(counts[source], day)
            raw = .7 * mass / (count + 2)
            if not math.isfinite(raw) or raw > .7 + 1e-12:
                raise ValueError("invalid transition weight")
            if source == target:
                self_links += 1
                continue
            if raw > 0 and _label(source) and _label(target):
                weighted.append((raw, source, target))
    weighted.sort(key=lambda row: (-row[0], row[1], row[2]))
    labels = set()
    edges = []
    for raw, source, target in weighted:
        if len(edges) >= max_edges:
            break
        if len(labels | {source, target}) > max_nodes:
            continue
        labels.update((source, target))
        edges.append(dict(source=_id(source), target=_id(target), weight=min(1., raw / .7),
                          raw_weight=raw, directed=True))
    for word, frequency in sorted(df.items(), key=lambda row: (-row[1], row[0])):
        if len(labels) >= max_nodes:
            break
        if _label(word):
            labels.add(word)
    nodes = [dict(id=_id(word), label=word, weight=df[word], kind="cue", memoryIds=[])
             for word in sorted(labels)]
    out = _empty("ready")
    out.update(nodes=nodes, edges=edges, as_of_day=day,
               tokenizer=snapshot.get("tokenizer","bigram-v1"),
               weight_kind="ma_transition_probability", display_scale=.7,
               total_nodes=len(df), total_directed_pairs=pair_count,
               omitted_self_links=self_links, omitted_nodes=len(df)-len(nodes),
               omitted_edges=pair_count-self_links-len(edges))
    return out


def view(db, owner, *, now=None):
    if not isinstance(owner, str) or not owner:
        raise PermissionError("authenticated owner required")
    now = time.time() if now is None else now
    if not _number(now) or now < 0:
        raise ValueError("invalid clock")
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='rebuild_ma_index'").fetchone():
        return _empty("not_indexed")
    row = db.execute("""SELECT revision,snapshot,sha256 FROM rebuild_ma_index
                        WHERE owner=? AND length(CAST(snapshot AS BLOB))<=?""",
                     (owner, ma_persistent.MAX_BYTES)).fetchone()
    if row is None:
        return _empty("not_indexed")
    revision, encoded, digest = row
    try:
        if ma_persistent.digest(encoded) != digest:
            return _empty("invalid_index")
        snapshot = json.loads(encoded)
        rows = snapshot["rows"]
        if snapshot.get("version") != 1 or not isinstance(rows, list) or len(rows) > MAX_ROWS:
            return _empty("invalid_index")
        # Graph mass is aggregated: if any source changed, individual stale
        # contributions cannot be safely removed without rebuilding the index.
        live = ma_history_sync.safe_events(ma_advisor.history(db, owner, "", before=now))
        if rows != live:
            return _empty("stale_index")
        if not rows:
            return _empty("empty")
        result = project(snapshot, now / 86400)
        result["revision"] = revision
        result["source_events"] = len(rows)
        return result
    except (ValueError, TypeError, KeyError, OverflowError, AttributeError):
        return _empty("invalid_index")


def semantic_view(db, owner, *, now=None, session=None, scoped_events=None):
    """Source-bound relation candidates, not verified facts or MA transition scores."""
    from .ma_runtime import relation_candidates as rc
    if not isinstance(owner, str) or not owner:
        raise PermissionError("authenticated owner required")
    now = time.time() if now is None else now
    def empty(status):
        return {**_empty(status), "scope":"recent_relation_candidates",
                "weight_kind":"source_count", "mode":"semantic"}
    if scoped_events is None and session is None and not rc.exists(db):
        return empty("not_indexed")
    events = (ma_history_sync.safe_events(ma_advisor.history(db, owner, "", before=now,session=session))
              if scoped_events is None else ma_history_sync.safe_events(scoped_events))
    live = {r["id"]:r["text"] for r in events if r["id"].endswith(":user")}
    groups = {}
    nodes = {}
    def node(label, session):
        # Names are surface strings, not canonical entity IDs. Only explicit self
        # labels are shared across conversations; all other labels remain local.
        is_self = label in ("我", "本人", "")
        key = _id(json.dumps(["self"] if is_self else [session,label], ensure_ascii=False))
        nodes.setdefault(key,dict(id=key,label="我" if is_self else label,
                                  kind="self" if is_self else "concept",
                                  weight=0,memoryIds=[]))
        return key
    if scoped_events is not None:
        # The graph uses the same display source window in both modes.
        # Look up the actual session from the authoritative owner-scoped row.
        def scoped_candidates():
            for ref,body in live.items():
                extracted=rc.extract(body)
                if not extracted:
                    continue
                row=db.execute("""SELECT t.session FROM rebuild_turns t
                    JOIN rebuild_sessions s ON s.id=t.session
                    WHERE t.id=? AND s.owner=? AND t.state='done'
                    AND NOT EXISTS (SELECT 1 FROM rebuild_session_options o
                        WHERE o.session=s.id AND o.deleted_at IS NOT NULL)""",
                    (ref.rsplit(":",1)[0],owner)).fetchone()
                if row is None or (session is not None and row[0]!=session):
                    continue
                for a,p,b,v,start,end in extracted:
                    yield ref,ma_advisor._digest(body),a,p,b,v,start,end,row[0]
        candidates=scoped_candidates()
    elif session is not None:
        # Extract directly from authorized live session sources; do not write
        # the global index or infer facts from unreviewed candidates.
        candidates=((ref,ma_advisor._digest(body),a,p,b,v,start,end,session)
                    for ref,body in live.items()
                    for a,p,b,v,start,end in rc.extract(body))
    else:
        candidates=db.execute(f"""SELECT g.ref,g.digest,g.subject,g.predicate,g.object,
            g.polarity,g.start,g.end,t.session FROM {rc.TABLE} g
            JOIN rebuild_turns t ON t.id=substr(g.ref,1,length(g.ref)-5)
            JOIN rebuild_sessions s ON s.id=t.session
            WHERE g.owner=? AND s.owner=? AND g.version=?
            ORDER BY t.created DESC,t.event DESC,g.ref LIMIT ?""",
            (owner,owner,rc.VERSION,MAX_ROWS))
    for row in candidates:
        ref,digest,a,p,b,v,start,end,session=row
        body=live.get(ref)
        if body is None or ma_advisor._digest(body)!=digest:
            continue
        if rc._live(db,owner,ref)!=body or (a,p,b,v,start,end) not in rc.extract(body):
            continue
        # Empty subject is not an explicit self assertion.
        if not a:
            continue
        source,target=node(a,session),node(b,session)
        if source==target:
            continue
        key=(source,target,p,v)
        groups[key]=groups.get(key,0)+1
    if not groups:
        return empty("empty")
    pairs={(a,b,p,v) for a,b,p,v in groups}
    edges=[]
    for (a,b,p,v),count in sorted(groups.items()):
        nodes[a]["weight"]+=count
        nodes[b]["weight"]+=count
        edges.append(dict(source=a,target=b,predicate=p,polarity=v,source_count=count,
                          weight=min(1.,count/4),raw_weight=None,directed=True,
                          conflict=(a,b,p,-v) in pairs,status="unreviewed_source_candidate"))
    used=set(); bounded=[]
    for e in edges:
        pair={e["source"],e["target"]}
        if len(bounded)>=MAX_EDGES or len(used|pair)>MAX_NODES:continue
        used.update(pair);bounded.append(e)
    edges=bounded
    result=empty("ready")
    result.update(nodes=[nodes[k] for k in sorted(used)],edges=edges,
                  total_nodes=len(used),total_directed_pairs=len(edges),
                  source_events=sum(groups.values()),display_scale=4,
                  identity_verified=False)
    return result

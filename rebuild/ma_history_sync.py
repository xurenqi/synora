"""Opt-in, bounded derived MA index in the same source SQLite transaction.

Caller holds the trusted owner scope and a write transaction. No network.
Raw history remains authoritative; non-append changes rebuild the window.
"""
import json
import os
from . import ma_advisor, ma_persistent, ma_learning

def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS rebuild_ma_index(
        owner TEXT PRIMARY KEY, revision INTEGER NOT NULL,
        snapshot TEXT NOT NULL, sha256 TEXT NOT NULL)""")

def invalidate(db,owner):
    # Also works after the feature has been disabled.
    from .ma_runtime import relation_candidates
    relation_candidates.invalidate(db,owner)
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='rebuild_ma_index'").fetchone():
        db.execute("DELETE FROM rebuild_ma_index WHERE owner=?",(owner,))

def safe_events(events):
    from . import longterm, ace_memory_tasks as mt
    out=[];seen=set()
    for event in events:
        if longterm.SENSITIVE.search(event["text"]) or mt.isolate(event["text"])[1]:
            continue
        out.append({**event,"parent":event["parent"] if event["parent"] in seen else ""})
        seen.add(event["id"])
    return out

def sync(db,owner,events,*,query=None,day=None):
    init(db)
    row=db.execute("SELECT revision,snapshot,sha256 FROM rebuild_ma_index WHERE owner=?",(owner,)).fetchone()
    revision=row[0] if row else 0
    state=None
    if row:
        if ma_persistent.digest(row[1])!=row[2]:
            raise ValueError("MA derived state checksum mismatch")
        state=json.loads(row[1])
    events=safe_events(events)
    ratings=ma_learning.for_query(db,owner,query,events) if query is not None else []
    output=ma_persistent.invoke("sync",state,events=events,query=query,day=day,ratings=ratings)
    if output["result"].get("sync")=="rebuild":
        ma_learning.prune(db,owner)
    if output["changed"]:
        snapshot=output["state"]
        if snapshot.get("version")!=1:
            raise ValueError("invalid MA snapshot")
        encoded=ma_persistent.encode(snapshot)
        revision+=1
        db.execute("""INSERT INTO rebuild_ma_index VALUES(?,?,?,?)
            ON CONFLICT(owner) DO UPDATE SET revision=excluded.revision,
            snapshot=excluded.snapshot,sha256=excluded.sha256""",
            (owner,revision,encoded,ma_persistent.digest(encoded)))
    return {**output["result"],"revision":revision}

def runner(db,owner):
    def run(packet):
        return sync(db,owner,packet["events"],query=packet["query"],day=packet["day"])
    return run

def refresh(db,owner,*,before):
    events=ma_advisor.history(db,owner,"",before=before)
    result=sync(db,owner,events)
    if os.environ.get("SYNORA_MA_EVIDENCE_MODE") in ("shadow","review"):
        # Same owner-scoped write transaction as history refresh.
        # Derived graph failure must not block ordinary memory refresh.
        db.execute("SAVEPOINT ma_relation_shadow")
        try:
            from .ma_runtime import relation_candidates
            result["relation_candidates"]=relation_candidates.sync(db,owner,events)
        except Exception:
            db.execute("ROLLBACK TO ma_relation_shadow")
            result["relation_shadow_unavailable"]=True
        finally:
            db.execute("RELEASE ma_relation_shadow")
    return result


def consolidate(db, owner, request, ref):
    """Apply explicit confirmation to the versioned derived DSH graph."""
    import time
    refresh(db,owner,before=time.time())
    row=db.execute("SELECT snapshot,sha256 FROM rebuild_ma_index WHERE owner=?", (owner,)).fetchone()
    if not row or ma_persistent.digest(row[0])!=row[1]:
        return
    state=json.loads(row[0])
    if not any(r["id"]==ref for r in state["rows"]):
        return
    output=ma_persistent.invoke("confirm",state,ref=ref,receipt=request+":"+ref)
    if output["changed"]:
        encoded=ma_persistent.encode(output["state"])
        db.execute("UPDATE rebuild_ma_index SET revision=revision+1,snapshot=?,sha256=? WHERE owner=?",
                   (encoded,ma_persistent.digest(encoded),owner))

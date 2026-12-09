"""Version-bound MA correction links, created only from reviewed dialogue evidence.

A link is a teacher interpretation of an explicit user correction, not proof
that every statement in the old utterance is false. Raw history is unchanged.
"""
from . import ma_advisor, ma_learning

TABLE = "rebuild_ma_supersedes"

def exists(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone())

def record(db, owner, turn, old_ref, old_quote, new_quote):
    if not isinstance(old_ref, str) or not old_ref.endswith(":user"):
        return False
    if not all(isinstance(q, str) and 4 <= len(q.strip()) <= 240 for q in (old_quote, new_quote)):
        return False
    old_turn = old_ref.rsplit(":", 1)[0]
    if old_turn == turn:
        return False
    old = ma_advisor._source(db, owner, old_turn, "user")
    new = ma_advisor._source(db, owner, turn, "user")
    if not ma_learning.safe(old) or not ma_learning.safe(new):
        return False
    if old_quote not in old or new_quote not in new or old_quote == new_quote:
        return False
    times = db.execute("SELECT id,event FROM rebuild_turns WHERE id IN (?,?)", (old_turn,turn)).fetchall()
    order = {r["id"]:r["event"] for r in times}
    if old_turn not in order or turn not in order or order[old_turn] >= order[turn]:
        return False
    offer = db.execute("SELECT * FROM rebuild_ma_offer WHERE owner=? AND request=? AND ref=?",
                       (owner,turn,old_ref)).fetchone() if ma_learning.exists(db) else None
    if not offer or not ma_learning.valid(db,owner,offer):
        return False
    db.execute("""CREATE TABLE IF NOT EXISTS rebuild_ma_supersedes(
        owner TEXT NOT NULL, old_ref TEXT NOT NULL, new_turn TEXT NOT NULL,
        old_digest TEXT NOT NULL, new_digest TEXT NOT NULL,
        old_quote TEXT NOT NULL, new_quote TEXT NOT NULL,
        PRIMARY KEY(owner,old_ref,new_turn,old_digest,new_digest,old_quote,new_quote))""")
    cur = db.execute("INSERT OR IGNORE INTO rebuild_ma_supersedes VALUES(?,?,?,?,?,?,?)",
                     (owner,old_ref,turn,ma_learning.hash_body(old),ma_learning.hash_body(new),old_quote,new_quote))
    return cur.rowcount == 1

def apply_review(db, owner, window, corrections):
    if not isinstance(corrections,list):
        return
    by_ref = {r["ref"]:r for r in window if r.get("ma_source") and r.get("visible_context",{}).get("complete")}
    for p in corrections[:12 if len(window)>6 else 6]:
        if not isinstance(p,dict) or set(p)!={"ref","old_quote","new_quote"}:
            continue
        if not isinstance(p["ref"],str):
            continue
        row = by_ref.get(p["ref"])
        if not row:
            continue
        old_quote,new_quote=p["old_quote"],p["new_quote"]
        if not isinstance(old_quote,str) or not isinstance(new_quote,str):
            continue
        source=row["ma_source"]
        if old_quote not in source["quote"] or new_quote not in row["user"]:
            continue
        record(db,owner,row["turn"],source["ref"],old_quote,new_quote)

def live_links(db,owner,rows,before):
    if not exists(db):
        return {}
    ids={r["id"] for r in rows}
    links={}
    for row in db.execute("""SELECT l.* FROM rebuild_ma_supersedes l
        JOIN rebuild_turns t ON t.id=l.new_turn
        WHERE l.owner=? AND t.created<=? ORDER BY t.event,l.new_turn""",(owner,before)):
        if row["old_ref"] not in ids:
            continue
        old=ma_advisor._source(db,owner,row["old_ref"].rsplit(":",1)[0],"user")
        new=ma_advisor._source(db,owner,row["new_turn"],"user")
        if not ma_learning.safe(old) or not ma_learning.safe(new):
            continue
        if ma_learning.hash_body(old)!=row["old_digest"] or ma_learning.hash_body(new)!=row["new_digest"]:
            continue
        if row["old_quote"] not in old or row["new_quote"] not in new:
            continue
        links.setdefault(row["old_ref"],[]).append(dict(row))
    return links

def remove_session(db,owner,session):
    if exists(db):
        db.execute("""DELETE FROM rebuild_ma_supersedes WHERE owner=? AND
            (new_turn IN (SELECT id FROM rebuild_turns WHERE session=?)
             OR old_ref IN (SELECT id||':user' FROM rebuild_turns WHERE session=?))""",(owner,session,session))

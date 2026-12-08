"""Explicit owner-scoped MA relevance feedback, separate from the derived graph.

Only the authenticated application layer may supply owner. No model-generated
feedback, no raw cue copies, no reward from merely selecting or projecting recall.
"""
from . import ma_advisor

MAX_OFFERS=768
MAX_RATINGS=4096

def exists(db):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='rebuild_ma_rating'").fetchone())

def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS rebuild_ma_offer(
        owner TEXT NOT NULL, request TEXT NOT NULL, ref TEXT NOT NULL,
        source_turn TEXT NOT NULL, role TEXT NOT NULL, source_digest TEXT NOT NULL,
        cue_digest TEXT NOT NULL, PRIMARY KEY(owner,request,ref))""")
    db.execute("""CREATE TABLE IF NOT EXISTS rebuild_ma_rating(
        owner TEXT NOT NULL, cue_digest TEXT NOT NULL, ref TEXT NOT NULL,
        request TEXT NOT NULL, source_turn TEXT NOT NULL, role TEXT NOT NULL,
        source_digest TEXT NOT NULL, rating INTEGER NOT NULL CHECK(rating IN (-1,1)),
        PRIMARY KEY(owner,cue_digest,ref))""")

def safe(body):
    from . import longterm, ace_memory_tasks as mt
    return isinstance(body,str) and bool(body.strip()) and not longterm.SENSITIVE.search(body) and not mt.isolate(body)[1]

def hash_body(body):
    return ma_advisor._digest(body)

def remember_offers(db,owner,request,query,proposal):
    if not proposal["candidates"] or not safe(query):return
    init(db)
    for item in proposal["candidates"]:
        body=ma_advisor._source(db,owner,item["turn"],item["role"])
        if not safe(body) or hash_body(body)!=item["digest"]:continue
        db.execute("""INSERT OR IGNORE INTO rebuild_ma_offer VALUES(?,?,?,?,?,?,?)""",
            (owner,request,item["ref"],item["turn"],item["role"],item["digest"],hash_body(query)))
    # Bound proposal receipts, not the independently saved learning records.
    db.execute("""DELETE FROM rebuild_ma_offer WHERE owner=? AND rowid IN
        (SELECT rowid FROM rebuild_ma_offer WHERE owner=? ORDER BY rowid DESC LIMIT -1 OFFSET ?)""",
        (owner,owner,MAX_OFFERS))

def valid(db,owner,row):
    cue=ma_advisor._source(db,owner,row["request"],"user")
    body=ma_advisor._source(db,owner,row["source_turn"],row["role"])
    return (safe(cue) and safe(body) and hash_body(cue)==row["cue_digest"]
            and hash_body(body)==row["source_digest"])

def options(db,owner,request):
    if not exists(db):return []
    out=[]
    for row in db.execute("""SELECT * FROM rebuild_ma_offer WHERE owner=? AND request=?
            ORDER BY rowid""",(owner,request)):
        if not valid(db,owner,row):continue
        rating=db.execute("""SELECT rating FROM rebuild_ma_rating WHERE owner=? AND cue_digest=? AND ref=? AND source_digest=?""",
                    (owner,row["cue_digest"],row["ref"],row["source_digest"])).fetchone()
        out.append({"ref":row["ref"],"role":row["role"],
                    "quote":ma_advisor._source(db,owner,row["source_turn"],row["role"])[:360],
                    "rating":rating[0] if rating else 0})
    return out

def rate(db,owner,request,ref,rating):
    if type(rating) is not int or rating not in (-1,0,1):raise ValueError("invalid MA rating")
    if not exists(db):raise KeyError("MA offer not found")
    row=db.execute("SELECT * FROM rebuild_ma_offer WHERE owner=? AND request=? AND ref=?",
                   (owner,request,ref)).fetchone()
    if row is None or not valid(db,owner,row):raise KeyError("MA offer not found or changed")
    key=(owner,row["cue_digest"],ref)
    old=db.execute("SELECT * FROM rebuild_ma_rating WHERE owner=? AND cue_digest=? AND ref=?",key).fetchone()
    if rating==0:
        db.execute("DELETE FROM rebuild_ma_rating WHERE owner=? AND cue_digest=? AND ref=?",key)
        return {"rating":0,"changed":old is not None}
    if old and old["rating"]==rating and old["source_digest"]==row["source_digest"] and valid(db,owner,old):
        return {"rating":rating,"changed":False}
    if old is None and db.execute("SELECT count(*) FROM rebuild_ma_rating WHERE owner=?",(owner,)).fetchone()[0]>=MAX_RATINGS:
        raise ValueError("MA rating capacity reached")
    db.execute("""INSERT INTO rebuild_ma_rating VALUES(?,?,?,?,?,?,?,?)
        ON CONFLICT(owner,cue_digest,ref) DO UPDATE SET request=excluded.request,
        source_turn=excluded.source_turn,role=excluded.role,source_digest=excluded.source_digest,rating=excluded.rating""",
        (*key,request,row["source_turn"],row["role"],row["source_digest"],rating))
    return {"rating":rating,"changed":True}

def for_query(db,owner,query,events):
    if not exists(db) or not safe(query):return []
    by_ref={e["id"]:e for e in events}
    out=[]
    rows=db.execute("SELECT * FROM rebuild_ma_rating WHERE owner=? AND cue_digest=? ORDER BY ref",
                    (owner,hash_body(query))).fetchall()
    for row in rows:
        if not valid(db,owner,row):
            db.execute("DELETE FROM rebuild_ma_rating WHERE owner=? AND cue_digest=? AND ref=?",
                       (owner,row["cue_digest"],row["ref"]))
            continue
        event=by_ref.get(row["ref"])
        if event and hash_body(event["text"])==row["source_digest"]:
            out.append({"ref":row["ref"],"rating":row["rating"]})
    return out

def prune(db,owner):
    if not exists(db):return
    # On non-append rebuild, remove feedback whose original source/cue changed.
    for row in db.execute("SELECT * FROM rebuild_ma_rating WHERE owner=?",(owner,)).fetchall():
        if not valid(db,owner,row):
            db.execute("DELETE FROM rebuild_ma_rating WHERE owner=? AND cue_digest=? AND ref=?",
                       (owner,row["cue_digest"],row["ref"]))
    for row in db.execute("SELECT * FROM rebuild_ma_offer WHERE owner=?",(owner,)).fetchall():
        if not valid(db,owner,row) and ma_advisor._source(db,owner,row["request"],"user") is not None:
            db.execute("DELETE FROM rebuild_ma_offer WHERE owner=? AND request=? AND ref=?",
                       (owner,row["request"],row["ref"]))

def remove_session(db,owner,session):
    if not exists(db):return
    for table in ("rebuild_ma_rating","rebuild_ma_offer"):
        db.execute(f"""DELETE FROM {table} WHERE owner=? AND
            (source_turn IN (SELECT id FROM rebuild_turns WHERE session=?)
            OR request IN (SELECT id FROM rebuild_turns WHERE session=?))""",(owner,session,session))

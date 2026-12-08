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
    from . import ma_supersedes
    ma_supersedes.remove_session(db,owner,session)
    if not exists(db):return
    for table in ("rebuild_ma_rating","rebuild_ma_offer", *(("rebuild_ma_fact_feedback",) if fact_table(db) else ())):
        db.execute(f"""DELETE FROM {table} WHERE owner=? AND
            (source_turn IN (SELECT id FROM rebuild_turns WHERE session=?)
            OR request IN (SELECT id FROM rebuild_turns WHERE session=?))""",(owner,session,session))


def fact_table(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE name='rebuild_ma_fact_feedback'").fetchone()


def record_fact(db, owner, request, ref, reward, *, teacher=False):
    """Explicit factual confirmation or correction of the offered source version."""
    import time
    if type(reward) is not int or reward not in ((-1,1) if teacher else (-2,2)):
        raise ValueError("invalid factual feedback")
    if not exists(db):
        raise KeyError("unknown MA offer")
    offer = db.execute("SELECT * FROM rebuild_ma_offer WHERE owner=? AND request=? AND ref=?",
                       (owner,request,ref)).fetchone()
    if not offer or not valid(db,owner,offer):
        raise KeyError("changed or missing MA source")
    db.execute("""CREATE TABLE IF NOT EXISTS rebuild_ma_fact_feedback(
        owner TEXT, request TEXT, ref TEXT, source_turn TEXT, role TEXT, source_digest TEXT,
        cue_digest TEXT, reward INTEGER, created REAL, source TEXT, PRIMARY KEY(owner,request,ref,source))""")
    source = "teacher" if teacher else "user"
    prior = db.execute("SELECT reward FROM rebuild_ma_fact_feedback WHERE owner=? AND request=? AND ref=? AND source=?",
                       (owner,request,ref,source)).fetchone()
    if prior:
        if prior[0] != reward:
            raise ValueError("conflicting feedback receipt")
        return {"changed":False}
    db.execute("INSERT INTO rebuild_ma_fact_feedback VALUES(?,?,?,?,?,?,?,?,?,?)",
               (owner,request,ref,offer["source_turn"],offer["role"],offer["source_digest"],
                offer["cue_digest"],reward,time.time(),source))
    if reward == 2:
        from . import ma_history_sync
        ma_history_sync.consolidate(db,owner,request,ref)
    return {"changed":True}


def fact_history(db, owner, rows):
    if not rows or not fact_table(db):
        return {}
    refs = [r["id"] for r in rows]
    placeholders = ",".join("?" for _ in refs)
    history = {}
    for row in db.execute(f"""SELECT f.*,t.prompt,
            (SELECT COUNT(*) FROM rebuild_turns n JOIN rebuild_sessions s ON n.session=s.id
             WHERE s.owner=f.owner AND n.created>f.created AND n.state='done') AS age_turns
        FROM rebuild_ma_fact_feedback f JOIN rebuild_turns t ON t.id=f.request
        WHERE f.owner=? AND f.ref IN ({placeholders}) ORDER BY f.created""", (owner,*refs)):
        if valid(db,owner,row):
            history.setdefault(row["ref"],[]).append(dict(row))
    return history


def fact_weights(records, query, encoder, relevant):
    if not records:
        return .75, 1.
    pos = neg = utility_pos = utility_neg = 0.
    q = encoder.encode([query], is_query=True)[0]
    for record in records:
        reward, age = record["reward"], record["age_turns"]
        decay = 2 ** (-age/400)
        if reward == 2:
            pos += 2*decay
        elif reward == -2:
            neg += 3.5*decay
        sim = float(q @ encoder.encode([record["prompt"]], is_query=True)[0])
        weight = max(0., (min(1.,sim)-.62)/.38)**1.5 * 2**(-age/100)
        # Ordinary relevance ratings are auxiliary, not equivalent to teacher
        # feedback or explicit factual confirmation/correction.
        if record.get("source") == "relevance":
            weight *= 0.1
        if reward > 0:
            utility_pos += reward * weight * relevant
        else:
            utility_neg += -reward * weight
    utility = 1 + .5*(utility_pos-utility_neg)/(4+utility_pos+utility_neg)
    return (3+pos)/(4+pos+neg), utility


def review_sources(db, owner, window):
    """Bind teacher labels to the actual excerpt and the current source version."""
    import json
    if not exists(db):
        return
    for turn in window:
        if not turn["visible_context"]["complete"]:
            continue
        source = turn.get("supplemental_evidence")
        if not source:
            row = db.execute("""SELECT e.payload FROM events e JOIN rebuild_turns t
                ON t.event=json_extract(e.payload,'$.chat_event')
                WHERE e.actor=? AND t.id=? AND e.topic='rebuild.ma.selection'
                AND json_extract(e.payload,'$.status')='projected' ORDER BY e.seq DESC LIMIT 1""",
                (owner, turn["turn"])).fetchone()
            if row:
                source = json.loads(row[0])
                if type(source.get("start")) is int and type(source.get("length")) is int:
                    tid, role = source["ref"].rsplit(":",1)
                    body = ma_advisor._source(db,owner,tid,role)
                    if body and hash_body(body)==source.get("digest"):
                        start=source["start"]
                        source["quote"]=body[start:start+source["length"]]
        if not source or not source.get("quote"):
            continue
        offer = db.execute("SELECT * FROM rebuild_ma_offer WHERE owner=? AND request=? AND ref=?",
                           (owner,turn["turn"],source["ref"])).fetchone()
        if offer and valid(db,owner,offer) and source["quote"] in ma_advisor._source(db,owner,offer["source_turn"],offer["role"]):
            turn["ma_source"] = {k:source[k] for k in ("ref","role","quote")}


def apply_review(db, owner, window, reviews):
    if not isinstance(reviews,list):
        return
    by_ref = {r["ref"]:r for r in window if r.get("ma_source")}
    for review in reviews:
        if not isinstance(review,dict) or set(review)!={"ref","rating"}:
            continue
        ref, rating = review["ref"], review["rating"]
        if isinstance(ref,str) and ref in by_ref and type(rating) is int and rating in (-1,1):
            turn=by_ref.pop(ref)
            record_fact(db,owner,turn["turn"],turn["ma_source"]["ref"],rating,teacher=True)

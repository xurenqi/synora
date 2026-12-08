"""Opt-in source-backed, bounded old-history lexical retrieval and MA expansion."""
from . import history_search, ma_learning, ma_persistent

SEEDS=6
POOL=48
MAX_ARCHIVE_TURNS=18
MAX_GRAMS=12
MAX_SHORT_SCAN=4096

def initialize(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE name='rebuild_ma_archive_fts'").fetchone():return
    db.execute("""CREATE VIRTUAL TABLE rebuild_ma_archive_fts USING fts5(
        prompt, answer, content='rebuild_turns', content_rowid='rowid', tokenize='trigram')""")
    db.execute("INSERT INTO rebuild_ma_archive_fts(rebuild_ma_archive_fts) VALUES('rebuild')")
    db.execute("""CREATE TRIGGER rebuild_ma_archive_insert AFTER INSERT ON rebuild_turns BEGIN
        INSERT INTO rebuild_ma_archive_fts(rowid,prompt,answer) VALUES(new.rowid,new.prompt,new.answer); END""")
    db.execute("""CREATE TRIGGER rebuild_ma_archive_delete AFTER DELETE ON rebuild_turns BEGIN
        INSERT INTO rebuild_ma_archive_fts(rebuild_ma_archive_fts,rowid,prompt,answer)
        VALUES('delete',old.rowid,old.prompt,old.answer); END""")
    db.execute("""CREATE TRIGGER rebuild_ma_archive_update AFTER UPDATE OF prompt,answer ON rebuild_turns BEGIN
        INSERT INTO rebuild_ma_archive_fts(rebuild_ma_archive_fts,rowid,prompt,answer)
        VALUES('delete',old.rowid,old.prompt,old.answer);
        INSERT INTO rebuild_ma_archive_fts(rowid,prompt,answer) VALUES(new.rowid,new.prompt,new.answer); END""")

def grams(query):
    q=history_search._norm(query[:512])
    found=list(dict.fromkeys(q[i:i+3] for i in range(max(0,len(q)-2))))
    if len(found)>MAX_GRAMS:
        found=[found[i*(len(found)-1)//(MAX_GRAMS-1)] for i in range(MAX_GRAMS)]
    return found

def events_from_rows(rows):
    events=[];prev={}
    for r in sorted(rows,key=lambda v:(v["created"],v["event"])):
        parent="";tail=prev.get(r["session"])
        if tail and r["previous_id"]==tail[0]:parent=tail[1]
        for role,field in (("user","prompt"),("ai","answer")):
            body=r[field]
            if not ma_learning.safe(body):
                parent=""
                continue
            ref=r["id"]+":"+role
            events.append(dict(id=ref,text=body,parent=parent,day=r["created"]/86400))
            parent=ref
        prev[r["session"]]=(r["id"],parent)
    return events

VISIBLE="""s.owner=? AND t.state='done' AND t.id<>? AND t.created<=?
    AND NOT EXISTS (SELECT 1 FROM rebuild_session_options o WHERE o.session=s.id AND o.deleted_at IS NOT NULL)"""

def retrieve(db,owner,request,query,*,before,recent,visible=()):
    if not ma_learning.safe(query):return []
    normalized=history_search._norm(query[:512])
    if len(normalized)<2:return []
    initialize(db)
    excluded={e["id"].rsplit(":",1)[0] for e in recent}|set(visible)|{request}
    cutoff=before;event_cutoff=2**62
    if recent:
        rid=recent[0]["id"].rsplit(":",1)[0]
        boundary=db.execute("SELECT created,event FROM rebuild_turns WHERE id=?",(rid,)).fetchone()
        cutoff=boundary["created"];event_cutoff=boundary["event"]
    old=" AND (t.created<? OR (t.created=? AND t.event<?))"
    params=(owner,request,before,cutoff,cutoff,event_cutoff)
    projection="SELECT t.id,t.session,t.created,t.event,t.prompt,t.answer"
    join=" FROM rebuild_turns t JOIN rebuild_sessions s ON s.id=t.session"
    terms=grams(query)
    if terms:
        expr=" OR ".join('"'+g.replace('"','""')+'"' for g in terms)
        rows=db.execute(projection+" FROM rebuild_ma_archive_fts f JOIN rebuild_turns t ON t.rowid=f.rowid "
            "JOIN rebuild_sessions s ON s.id=t.session WHERE rebuild_ma_archive_fts MATCH ? AND "+VISIBLE+old+
            " ORDER BY t.created DESC,t.event DESC LIMIT ?",(expr,*params,POOL)).fetchall()
    else:
        rows=db.execute("WITH old AS ("+projection+join+" WHERE "+VISIBLE+old+
            " ORDER BY t.created DESC,t.event DESC LIMIT ?) SELECT * FROM old WHERE "
            "instr(prompt,?)>0 OR instr(answer,?)>0 LIMIT ?",(*params,MAX_SHORT_SCAN,query[:512],query[:512],POOL)).fetchall()
    scored=[]
    for r in rows:
        if r["id"] in excluded:continue
        score=max((history_search._fuzzy(history_search._norm(r[k]),normalized)
                for k in ("prompt","answer") if ma_learning.safe(r[k])),default=0)
        if score>=.35:scored.append((score,r["event"],r))
    scored.sort(key=lambda x:(-x[0],-x[1]))
    selected={}
    for _,_,seed in scored[:SEEDS]:
        selected[seed["id"]]=dict(seed)
        for direction,order in (("<","DESC"),(">","ASC")):
            near=db.execute(projection+join+" WHERE "+VISIBLE+old+
                " AND t.session=? AND (t.created "+direction+" ? OR (t.created=? AND t.event "+direction+" ?))"
                " ORDER BY t.created "+order+",t.event "+order+" LIMIT 1",
                (*params,seed["session"],seed["created"],seed["created"],seed["event"])).fetchone()
            if near and near["id"] not in excluded:selected[near["id"]]=dict(near)
    rows=list(selected.values())[:MAX_ARCHIVE_TURNS]
    for row in rows:
        prior=db.execute("SELECT id FROM rebuild_turns WHERE session=? AND state='done' AND "
            "(created<? OR (created=? AND event<?)) ORDER BY created DESC,event DESC LIMIT 1",
            (row["session"],row["created"],row["created"],row["event"])).fetchone()
        row["previous_id"]=prior[0] if prior else None
    return events_from_rows(rows)

def advise(db,owner,request,query,*,before,recent,visible=()):
    events=retrieve(db,owner,request,query,before=before,recent=recent,visible=visible)
    if not events:return {"events":[],"candidates":[]}
    ratings=ma_learning.for_query(db,owner,query,events)
    out=ma_persistent.invoke("sync",None,events=events,query=query,day=before/86400,ratings=ratings)
    # An identical cue is not useful supplemental evidence. Keep it as a seed.
    current=history_search._norm(query)
    bodies={event["id"]:history_search._norm(event["text"]) for event in events}
    return {"events":events,"candidates":[row for row in out["result"]["candidates"]
            if bodies.get(row["ref"]) and bodies[row["ref"]] not in current]}

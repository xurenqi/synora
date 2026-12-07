"""Owner-visible application context, not private model reasoning.

Read existing dialogue records without inference. Exact retained turn references
are recorded at assembly; old turns without that evidence are marked unknown.
"""
from __future__ import annotations
from . import observe
from .layers import history_limit

PAGE=20

def view(chat,owner,session=None,offset=0):
    if not owner:
        raise PermissionError("owner required")
    if type(offset) is not int or not 0<=offset<=1000000:
        raise ValueError("invalid history offset")
    with chat.store.transaction(write=False) as db:
        latest=None
        candidate=[]
        if session is not None:
            chat._owner(db,owner,session)
            last=db.execute("""SELECT t.id,t.provider,t.created,e.payload
                FROM rebuild_turns t JOIN events e ON e.seq=t.event
                WHERE t.session=? ORDER BY t.created DESC,t.rowid DESC LIMIT 1""",(session,)).fetchone()
            candidate=[dict(r) for r in db.execute("""SELECT id,prompt,answer,provider,created
                FROM rebuild_turns WHERE session=? AND state='done'
                ORDER BY created DESC,rowid DESC LIMIT ?""",(session,history_limit(db,session)))]
            candidate.reverse()
            if last:
                evidence=observe.obj(last["payload"])
                recorded=evidence.get("layer_view")
                latest={"turn":last["id"],"provider":last["provider"],"created":last["created"],
                        "recorded":isinstance(recorded,dict),
                        "selected":evidence.get("selected_context_snapshot"),
                        "auxiliary":evidence.get("auxiliary_context_snapshot"),
                        "recall":evidence.get("recall_snapshot")}
                if isinstance(recorded,dict):
                    ids=recorded.get("history_turns",[])
                    history=[]
                    for tid in ids:
                        row=db.execute("""SELECT id,prompt,answer,provider,created FROM rebuild_turns
                            WHERE session=? AND id=? AND state='done'""",(session,tid)).fetchone()
                        if row is not None:
                            history.append(dict(row))
                    latest.update({"history":history,"retained":len(ids),"units":recorded.get("units"),
                                   "layers":recorded.get("layers"),"base":evidence.get("base_cognition_snapshot"),
                                   "manual":evidence.get("manual_context_snapshot",{}),
                                   "feedback_route":recorded.get("feedback_route"),"long_term":recorded.get("long_term",[]),"ds_records":recorded.get("ds_records",[])})
        where="""FROM rebuild_turns t JOIN rebuild_sessions s ON s.id=t.session
            LEFT JOIN rebuild_session_options o ON o.session=s.id
            WHERE s.owner=? AND o.deleted_at IS NULL AND t.state='done'"""
        count=db.execute("SELECT COUNT(*) "+where,(owner,)).fetchone()[0]
        archive=[dict(r) for r in db.execute("""SELECT t.id,t.prompt,t.answer,t.provider,t.created,s.title """
            +where+" ORDER BY t.created DESC,t.rowid DESC LIMIT ? OFFSET ?",(owner,PAGE,offset))]
        return {"latest":latest,"candidate":candidate,"archive":archive,
                "archive_count":count,"offset":offset,"page_size":PAGE}

"""Offline, narrow activation transitions for explicit feedback or native decisions.

The operator must stop web and worker services and other trusted producers.
A shared process lock protects new worker/CLI processes even after their live
lease expires. Older deployed workers do not hold it and must be stopped first.
No config files, event cursors, receipts or provider settings are rewritten.
"""
from __future__ import annotations
import argparse
from contextlib import contextmanager, closing
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import time
from .chat_activation import Activation, CONSUMER
from .store import Conflict, Store

@contextmanager
def activation_lock(db_path, *, exclusive=False):
    import fcntl
    path=Path(db_path).expanduser().resolve()
    path.parent.mkdir(parents=True,exist_ok=True)
    fd=os.open(path.with_name(path.name+".activation.lock"),os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode&0o077 or info.st_nlink!=1:
            raise PermissionError("private activation lock required")
        try:
            fcntl.flock(fd,(fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH)|fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise Conflict("activation transition or worker is active") from exc
        yield
    finally:
        os.close(fd)

def _table(db,name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone() is not None

def _private_check(config,scope):
    if not isinstance(scope,dict) or set(scope)!={"identity","principals","targets","reads"}:
        raise ValueError("explicit feedback scope required")
    ident=scope["identity"]
    if not isinstance(ident,str) or not re.fullmatch("[0-9a-f]{32}",ident) or ident not in config["bindings"]:
        raise ValueError("existing AI binding required")
    principals=scope["principals"]
    if (not isinstance(principals,dict) or not 1<=len(principals)<=4 or
        any(not isinstance(k,str) or not k.strip() or len(k)>128 or
            not isinstance(v,str) or v not in config["providers"] for k,v in principals.items())):
        raise ValueError("explicit provider bindings required")
    def ids(value,limit):
        if (not isinstance(value,list) or len(value)>limit or
            any(not isinstance(x,str) or not re.fullmatch("[0-9a-f]{32}",x) for x in value) or
            len(set(value))!=len(value)):
            raise ValueError("bounded unique block selection required")
        return set(value)
    targets=ids(scope["targets"],8)
    reads=ids(scope["reads"],16)|targets
    if not targets:
        raise ValueError("feedback target required")
    root=Path(config["cognition"]["root"])
    path=root/(ident+".sqlite3")
    if not root.is_absolute():
        raise ValueError("absolute private root required")
    for item,directory in ((root,True),(path,False)):
        info=item.lstat()
        valid=stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink==1
        if not valid or info.st_uid!=os.geteuid() or info.st_mode&0o077:
            raise PermissionError("private cognitive database required")
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        db.execute("BEGIN")
        for key in reads:
            row=db.execute("SELECT kind FROM blocks WHERE id=?",(key,)).fetchone()
            if row is None or key in targets and row[0].startswith("evidence."):
                raise Conflict("missing block or immutable evidence target")
        # Never infer that a queued or uncertain historical feedback event is safe.
        count=db.execute("SELECT count(*) FROM events WHERE topic='cognition.feedback.requested'").fetchone()[0]
        if not count:
            return 0
        if not all(_table(db,x) for x in ("cognitive_experiments","event_deliveries","model_calls")):
            return count
        return db.execute("""SELECT count(*) FROM events e
            LEFT JOIN cognitive_experiments x ON x.event_seq=e.seq
            LEFT JOIN event_deliveries d ON d.seq=e.seq AND d.consumer='cognitive-feedback-v1'
            WHERE e.topic='cognition.feedback.requested'
            AND (x.receipt IS NULL OR d.status IS NULL OR d.status!='done'
                 OR EXISTS(SELECT 1 FROM model_calls m WHERE m.event_seq=e.seq AND m.status!='done'))""").fetchone()[0]

def transition_feedback(db_path,old,new):
    """Trusted offline operation; enable or disable, never rebind ordinary chat."""
    if not isinstance(old,dict) or not isinstance(new,dict):
        raise ValueError("explicit configurations required")
    base={"providers","bindings","cognition"}
    if ({k:v for k,v in old.items() if k!="feedback"}!={k:v for k,v in new.items() if k!="feedback"} or
        set(old)-{"feedback"}!=base or set(new)-{"feedback"}!=base or
        ("feedback" in old)==("feedback" in new)):
        raise Conflict("only adding or removing feedback is permitted")
    enable="feedback" in new
    before,after=Activation.fingerprint(old),Activation.fingerprint(new)
    path=Path(db_path).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError("existing chat database required")
    with activation_lock(path,exclusive=True):
        store=Store(path)
        with store.transaction() as db:
            row=db.execute("SELECT * FROM chat_activation WHERE singleton=1").fetchone()
            if row is None or row["consumer"]!=CONSUMER or row["fingerprint"]!=before:
                raise Conflict("existing activation fingerprint differs")
            cursor=db.execute("SELECT cursor FROM event_consumers WHERE name=?",(CONSUMER,)).fetchone()
            tail=db.execute("SELECT coalesce(max(seq),0) FROM events").fetchone()[0]
            if cursor is None or cursor[0]!=tail or cursor[0]<row["baseline"]:
                raise Conflict("chat queue must be drained before transition")
            if db.execute("SELECT 1 FROM event_deliveries WHERE consumer=? AND status!='done' LIMIT 1",(CONSUMER,)).fetchone():
                raise Conflict("unresolved chat delivery")
            if _table(db,"chat_live") and db.execute("SELECT 1 FROM chat_live WHERE expires>? LIMIT 1",(time.time(),)).fetchone():
                raise Conflict("live worker lease has not ended")
            scope=(new if enable else old)["feedback"]
            ident=scope["identity"]
            member=db.execute("SELECT kind FROM chat_members WHERE id=?",(ident,)).fetchone()
            if member is None or member[0]!="ai":
                raise Conflict("feedback requires registered AI")
            unresolved=_private_check(new if enable else old,scope)
            if enable and unresolved:
                raise Conflict("unresolved historical feedback; reconcile before enabling")
            # Disabling is allowed to revoke future work, preserving unresolved receipts.
            db.execute("""CREATE TABLE IF NOT EXISTS chat_activation_transitions(
                seq INTEGER PRIMARY KEY AUTOINCREMENT, old_fingerprint TEXT NOT NULL,
                new_fingerprint TEXT NOT NULL, mode TEXT NOT NULL, baseline INTEGER NOT NULL,
                cursor INTEGER NOT NULL, unresolved_feedback INTEGER NOT NULL, created REAL NOT NULL)""")
            seq=db.execute("INSERT INTO chat_activation_transitions(old_fingerprint,new_fingerprint,mode,baseline,cursor,unresolved_feedback,created) VALUES(?,?,?,?,?,?,?)",
                (before,after,"enable" if enable else "disable",row["baseline"],cursor[0],unresolved,time.time())).lastrowid
            db.execute("UPDATE chat_activation SET fingerprint=? WHERE singleton=1",(after,))
            return {"transition":seq,"mode":"enable" if enable else "disable","baseline":row["baseline"],
                    "cursor":cursor[0],"unresolved_feedback":unresolved,"fingerprint":after}

def transition_envelope(db_path,old,new,provider):
    """Switch only one explicitly selected shared provider's strict capability.

    The operator must stop all producers and wait for the live lease to end.
    This changes the activation fingerprint and records the transition only;
    configuration installation and gateway readiness are separate operations.
    """
    from copy import deepcopy
    mode="synora_reply_v1:strict"
    if (not isinstance(old,dict) or not isinstance(new,dict)
        or set(old)!=set(new) or set(old)!={"providers","bindings","cognition","feedback"}
        or not isinstance(provider,str) or not provider):
        raise ValueError("explicit existing feedback configurations required")
    if (not isinstance(old["providers"],dict) or not isinstance(new["providers"],dict)
        or provider not in old["providers"] or provider not in new["providers"]):
        raise Conflict("existing provider required")
    a,b=old["providers"][provider],new["providers"][provider]
    keys={"kind","socket","model","max_tokens"}
    if (not isinstance(a,dict) or not isinstance(b,dict)
        or a.get("kind")!="shared" or b.get("kind")!="shared"
        or set(a) not in (keys,keys|{"decision_envelope"})
        or set(b) not in (keys,keys|{"decision_envelope"})
        or ("decision_envelope" in a)==("decision_envelope" in b)
        or any(x.get("decision_envelope",mode)!=mode for x in (a,b))):
        raise Conflict("only adding or removing the validated strict shared capability is permitted")
    stripped_old,stripped_new=deepcopy(old),deepcopy(new)
    for cfg in (stripped_old,stripped_new):cfg["providers"][provider].pop("decision_envelope",None)
    if Activation.fingerprint(stripped_old)!=Activation.fingerprint(stripped_new):
        raise Conflict("unrelated configuration changes forbidden")
    if provider not in old["bindings"].values():
        raise Conflict("provider must be an existing ordinary chat binding")
    before,after=Activation.fingerprint(old),Activation.fingerprint(new)
    action="envelope_enable" if "decision_envelope" in b else "envelope_disable"
    path=Path(db_path).expanduser().resolve()
    if not path.is_file():raise FileNotFoundError("existing chat database required")
    with activation_lock(path,exclusive=True):
        store=Store(path)
        with store.transaction() as db:
            row=db.execute("SELECT * FROM chat_activation WHERE singleton=1").fetchone()
            if row is None or row["consumer"]!=CONSUMER or row["fingerprint"]!=before:
                raise Conflict("existing activation fingerprint differs")
            cursor=db.execute("SELECT cursor FROM event_consumers WHERE name=?",(CONSUMER,)).fetchone()
            tail=db.execute("SELECT coalesce(max(seq),0) FROM events").fetchone()[0]
            if cursor is None or cursor[0]!=tail or cursor[0]<row["baseline"]:
                raise Conflict("chat queue must be drained before transition")
            if db.execute("SELECT 1 FROM event_deliveries WHERE status!='done' LIMIT 1").fetchone():
                raise Conflict("unresolved chat delivery")
            if _table(db,"chat_live") and db.execute("SELECT 1 FROM chat_live WHERE expires>? LIMIT 1",(time.time(),)).fetchone():
                raise Conflict("live worker lease has not ended")
            if _table(db,"chat_cognition_choices") and db.execute("SELECT 1 FROM chat_cognition_choices WHERE status='selected' LIMIT 1").fetchone():
                raise Conflict("unresolved cognition selection")
            scope=old["feedback"]
            if _private_check(old,scope):
                raise Conflict("unresolved feedback")
            # Inspect every configured private space, not only the changed provider.
            root=Path(old["cognition"]["root"])
            for ident in old["bindings"]:
                if not re.fullmatch("[0-9a-f]{32}",ident):
                    raise Conflict("invalid private identity")
                member=db.execute("SELECT kind FROM chat_members WHERE id=?",(ident,)).fetchone()
                if member is None or member[0]!="ai":raise Conflict("invalid AI binding")
                private=root/(ident+".sqlite3")
                info=private.lstat()
                if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1 or info.st_uid!=os.geteuid() or info.st_mode&0o077:
                    raise PermissionError("private cognitive database required")
                with closing(sqlite3.connect(private.as_uri()+"?mode=ro",uri=True)) as k:
                    k.execute("BEGIN")
                    if _table(k,"model_calls") and k.execute("SELECT 1 FROM model_calls WHERE status!='done' LIMIT 1").fetchone():
                        raise Conflict("unresolved private model call")
                    if _table(k,"chat_observation_intake") and k.execute("SELECT 1 FROM chat_observation_intake WHERE status='pending' LIMIT 1").fetchone():
                        raise Conflict("unresolved observation intake")
            db.execute("""CREATE TABLE IF NOT EXISTS chat_activation_transitions(
                seq INTEGER PRIMARY KEY AUTOINCREMENT, old_fingerprint TEXT NOT NULL,
                new_fingerprint TEXT NOT NULL, mode TEXT NOT NULL, baseline INTEGER NOT NULL,
                cursor INTEGER NOT NULL, unresolved_feedback INTEGER NOT NULL, created REAL NOT NULL)""")
            seq=db.execute("INSERT INTO chat_activation_transitions(old_fingerprint,new_fingerprint,mode,baseline,cursor,unresolved_feedback,created) VALUES(?,?,?,?,?,0,?)",
                (before,after,action,row["baseline"],cursor[0],time.time())).lastrowid
            db.execute("UPDATE chat_activation SET fingerprint=? WHERE singleton=1",(after,))
            return {"transition":seq,"mode":action,"baseline":row["baseline"],
                    "cursor":cursor[0],"unresolved_feedback":0,"fingerprint":after}

def main():
    p=argparse.ArgumentParser(description="Offline feedback activation transition; both services must be stopped")
    p.add_argument("--db",required=True)
    p.add_argument("--old-config",required=True)
    p.add_argument("--new-config",required=True)
    p.add_argument("--services-stopped",action="store_true",required=True,
                   help="Operator confirms web, worker and other trusted producers are stopped")
    p.add_argument("--decision-envelope-provider",help="Switch only this existing shared provider strict capability")
    a=p.parse_args()
    old=json.loads(Path(a.old_config).read_text(encoding="utf-8"))
    new=json.loads(Path(a.new_config).read_text(encoding="utf-8"))
    result=transition_envelope(a.db,old,new,a.decision_envelope_provider) if a.decision_envelope_provider else transition_feedback(a.db,old,new)
    print(json.dumps(result),flush=True)
if __name__=="__main__":
    main()

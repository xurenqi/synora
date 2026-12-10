"""Private SQLite-backed MA research engine, independent of production Chat.

The caller supplies a trusted owner scope. This is not an authentication API.
Original source lifecycle synchronization must precede production integration.
"""
from __future__ import annotations
import hashlib
import json
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

WORKER=Path(__file__).resolve().parent/"ma_runtime"/"persistent_worker.mjs"
MAX_BYTES=32*1024*1024

def encode(value):
    return json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(",",":"))

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def invoke(op,state,**args):
    if op=="sync":
        import os
        if os.environ.get("SYNORA_MA_TOKENIZER","bigram")=="lexical":
            from .ma_runtime.lexical_adapter import prepare
            mapping,version=prepare(args["events"],state,args.get("query"))
            args.update(cues=list(mapping.items()),tokenizer=version)
        else:
            args["tokenizer"]="bigram-v1"
    packet=encode(dict(op=op,state=state,**args))
    if len(packet.encode())>MAX_BYTES:raise ValueError("MA request too large")
    try:
        r=subprocess.run(["node",str(WORKER)],input=packet,text=True,
             capture_output=True,check=True,timeout=8)
    except (OSError,subprocess.SubprocessError):
        raise RuntimeError("MA operation failed; state unchanged") from None
    if len(r.stdout.encode())>MAX_BYTES:raise ValueError("MA result too large")
    output=json.loads(r.stdout)
    if type(output.get("changed")) is not bool or not isinstance(output.get("result"),dict):
        raise ValueError("invalid worker result")
    return output

class PersistentMA:
    def __init__(self,path):
        self.path=Path(path)
        with closing(self._connect()) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS ma_state(
                owner TEXT PRIMARY KEY,revision INTEGER NOT NULL,
                snapshot TEXT NOT NULL,sha256 TEXT NOT NULL)""")

    def _connect(self):
        # Use an operator-controlled private directory; no production database.
        return sqlite3.connect(self.path,timeout=8,isolation_level=None)

    def _call(self,owner,op,**args):
        if not isinstance(owner,str) or not owner or len(owner)>128:
            raise ValueError("trusted owner scope required")
        mutate=op in ("observe","feedback","confirm")
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE" if mutate else "BEGIN")
            row=db.execute("SELECT revision,snapshot,sha256 FROM ma_state WHERE owner=?",(owner,)).fetchone()
            revision=0 if row is None else row[0]
            state=None
            if row is not None:
                if digest(row[1])!=row[2]:raise ValueError("MA state checksum mismatch")
                state=json.loads(row[1])
            output=invoke(op,state,**args)
            if output["changed"]:
                if not mutate or not isinstance(output.get("state"),dict) or output["state"].get("version")!=1:
                    raise ValueError("unexpected MA mutation")
                snapshot=encode(output["state"])
                revision+=1
                db.execute("""INSERT INTO ma_state VALUES(?,?,?,?)
                    ON CONFLICT(owner) DO UPDATE SET revision=excluded.revision,
                    snapshot=excluded.snapshot,sha256=excluded.sha256""",
                    (owner,revision,snapshot,digest(snapshot)))
            db.commit()
            return {**output["result"],"revision":revision}

    def observe(self,owner,events):
        return self._call(owner,"observe",events=events)

    def inspect(self,owner,query,context="",*,day=None,now=None,mode="P",limit=8):
        return self._call(owner,"inspect",query=query,context=context,day=day,now=now,mode=mode,limit=limit)

    def feedback(self,owner,query,context,ref,rating):
        if not isinstance(query,str) or not isinstance(context,str) or type(rating) is not int:
            raise ValueError("invalid feedback")
        return self._call(owner,"feedback",query=query,context=context,ref=ref,rating=rating)

    def confirm(self,owner,ref,receipt):
        return self._call(owner,"confirm",ref=ref,receipt=receipt)

    def stats(self,owner):
        return self._call(owner,"stats")

"""Durable activation fence for the single operator-controlled chat worker."""
from __future__ import annotations
import hashlib
import json
import time
from .store import Conflict

CONSUMER="chat-worker-v1"

class Activation:
    def __init__(self,store):
        self.store=store
        with store.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS chat_activation(
                singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                consumer TEXT NOT NULL, fingerprint TEXT NOT NULL,
                baseline INTEGER NOT NULL, created REAL NOT NULL)""")

    @staticmethod
    def fingerprint(config):
        # Config contains only non-secret provider parameters and env variable names.
        return hashlib.sha256(json.dumps(config,sort_keys=True,ensure_ascii=False,
                              allow_nan=False,separators=(",",":")).encode()).hexdigest()

    def initialize(self,consumer,config):
        if consumer.name!=CONSUMER or consumer.store.path.resolve()!=self.store.path.resolve():
            raise ValueError("canonical chat consumer required")
        digest=self.fingerprint(config)
        with self.store.transaction() as db:
            row=db.execute("SELECT * FROM chat_activation WHERE singleton=1").fetchone()
            if row:
                if row["consumer"]!=consumer.name or row["fingerprint"]!=digest:
                    raise Conflict("existing activation configuration differs")
                return {"baseline":row["baseline"],"created":False}
            current=db.execute("SELECT cursor FROM event_consumers WHERE name=?",(consumer.name,)).fetchone()
            if current is None or current["cursor"]!=0 or db.execute(
                "SELECT 1 FROM event_deliveries WHERE consumer=? LIMIT 1",(consumer.name,)).fetchone():
                raise Conflict("existing delivery history requires explicit reconciliation")
            tail=db.execute("SELECT coalesce(max(seq),0) FROM events").fetchone()[0]
            # One transaction: never race a producer between reading tail and setting cursor.
            db.execute("UPDATE event_consumers SET cursor=? WHERE name=?",(tail,consumer.name))
            db.execute("INSERT INTO chat_activation VALUES(1,?,?,?,?)",(consumer.name,digest,tail,time.time()))
            return {"baseline":tail,"created":True}

    def require(self,consumer,config):
        if consumer.name!=CONSUMER or consumer.store.path.resolve()!=self.store.path.resolve():
            raise ValueError("canonical chat consumer required")
        digest=self.fingerprint(config)
        with self.store.transaction(write=False) as db:
            row=db.execute("SELECT * FROM chat_activation WHERE singleton=1").fetchone()
            cursor=db.execute("SELECT cursor FROM event_consumers WHERE name=?",(consumer.name,)).fetchone()
            if row is None or cursor is None or row["consumer"]!=consumer.name or row["fingerprint"]!=digest:
                raise Conflict("worker not initialized for this configuration")
            if cursor["cursor"]<row["baseline"]:
                raise Conflict("consumer cursor predates activation")
            return {"baseline":row["baseline"],"cursor":cursor["cursor"]}

"""Fail-closed chat admission from the live, initialized worker and shared grant."""
from __future__ import annotations
import json
import time
import uuid
import stat
from pathlib import Path
from .chat_activation import Activation, CONSUMER
from .shared_model_gateway import grant_active
from .store import Conflict

TTL=8

class LiveChat:
    def __init__(self,store,config,grant):
        self.store=store
        self.config=config
        self.grant=Path(grant)
        self.fingerprint=Activation.fingerprint(config)
        self.instance=uuid.uuid4().hex
        self.bindings=dict(config["bindings"])
        self.providers=config["providers"]
        if not self.bindings or any(self.providers[name].get("kind")!="shared" for name in self.bindings.values()):
            raise ValueError("live chat requires shared model bindings")
        with store.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS chat_live(
                singleton INTEGER PRIMARY KEY CHECK(singleton=1), instance TEXT NOT NULL,
                fingerprint TEXT NOT NULL, expires REAL NOT NULL)""")

    def _activation(self,db):
        a=db.execute("SELECT fingerprint,baseline FROM chat_activation WHERE singleton=1 AND consumer=?",(CONSUMER,)).fetchone()
        c=db.execute("SELECT cursor FROM event_consumers WHERE name=?",(CONSUMER,)).fetchone()
        return a is not None and c is not None and a["fingerprint"]==self.fingerprint and c["cursor"]>=a["baseline"]

    def _healthy(self,db):
        if not self._activation(db):
            return False
        return db.execute("""SELECT 1 FROM event_deliveries WHERE consumer=? AND
            (status='uncertain' OR (status='leased' AND expires<=?)) LIMIT 1""",(CONSUMER,time.time())).fetchone() is None

    def _socket_ready(self,target):
        name=self.bindings.get(target)
        if name is None:return False
        try:
            return stat.S_ISSOCK(Path(self.providers[name]["socket"]).lstat().st_mode)
        except OSError:return False

    def pulse(self):
        with self.store.transaction() as db:
            if not self._healthy(db):raise Conflict("worker activation or delivery unhealthy")
            current=db.execute("SELECT instance,expires FROM chat_live WHERE singleton=1").fetchone()
            now=time.time()
            if current and current["expires"]>now and current["instance"]!=self.instance:
                raise Conflict("another live worker is registered")
            db.execute("INSERT INTO chat_live VALUES(1,?,?,?) ON CONFLICT(singleton) DO UPDATE SET instance=excluded.instance,fingerprint=excluded.fingerprint,expires=excluded.expires",
                       (self.instance,self.fingerprint,now+TTL))

    def close(self):
        with self.store.transaction() as db:
            db.execute("DELETE FROM chat_live WHERE singleton=1 AND instance=?",(self.instance,))

    def ready(self,db,target):
        if not grant_active(self.grant) or not self._socket_ready(target):
            return False
        row=db.execute("SELECT fingerprint,expires FROM chat_live WHERE singleton=1").fetchone()
        return bool(row and row["fingerprint"]==self.fingerprint and row["expires"]>time.time() and self._healthy(db))

    def member_ready(self,target):
        with self.store.transaction(write=False) as db:
            return self.ready(db,target)

    def admit(self,db,target):
        if not self.ready(db,target):raise Conflict("AI unavailable")

    def active(self,target):
        # Used immediately before inference. Revocation also checked at the API gateway.
        return self.member_ready(target)

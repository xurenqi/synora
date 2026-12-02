"""Durable ordered event consumers with explicit uncertainty resolution."""
from __future__ import annotations

import json
import time
import uuid
from .store import Conflict, encode


class EventConsumer:
    """A consumer owns one in-flight event; expired work is never replayed blindly."""
    def __init__(self, store, name):
        if not isinstance(name, str) or not name.strip() or len(name) > 128:
            raise ValueError("invalid consumer name")
        self.store, self.name = store, name
        with store.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS event_consumers(
                name TEXT PRIMARY KEY, cursor INTEGER NOT NULL DEFAULT 0
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS event_deliveries(
                consumer TEXT NOT NULL REFERENCES event_consumers(name),
                seq INTEGER NOT NULL REFERENCES events(seq),
                status TEXT NOT NULL CHECK(status IN ('leased','done','uncertain','retry')),
                ticket TEXT, expires REAL, attempts INTEGER NOT NULL,
                receipt TEXT, PRIMARY KEY(consumer,seq)
            )""")
            db.execute("INSERT OR IGNORE INTO event_consumers(name) VALUES(?)", (name,))

    def claim(self, lease_seconds=60):
        if type(lease_seconds) is not int or not 1 <= lease_seconds <= 3600:
            raise ValueError("invalid lease")
        now = time.time()
        with self.store.transaction() as db:
            cursor = db.execute("SELECT cursor FROM event_consumers WHERE name=?", (self.name,)).fetchone()[0]
            event = db.execute("SELECT * FROM events WHERE seq>? ORDER BY seq LIMIT 1", (cursor,)).fetchone()
            if event is None:
                return None
            seq = event["seq"]
            delivery = db.execute("SELECT * FROM event_deliveries WHERE consumer=? AND seq=?", (self.name,seq)).fetchone()
            if delivery is not None:
                if delivery["status"] == "leased" and delivery["expires"] <= now:
                    db.execute("UPDATE event_deliveries SET status='uncertain',ticket=NULL,expires=NULL WHERE consumer=? AND seq=?", (self.name,seq))
                    return None
                if delivery["status"] != "retry":
                    return None
            ticket = uuid.uuid4().hex
            db.execute("""INSERT INTO event_deliveries(consumer,seq,status,ticket,expires,attempts)
                VALUES(?,?,'leased',?,?,1)
                ON CONFLICT(consumer,seq) DO UPDATE SET status='leased',ticket=excluded.ticket,
                    expires=excluded.expires,attempts=event_deliveries.attempts+1""",
                (self.name,seq,ticket,now+lease_seconds))
            return {"event":{**dict(event),"payload":json.loads(event["payload"])},
                    "ticket":ticket,"expires":now+lease_seconds}

    def status(self):
        with self.store.transaction() as db:
            db.execute("""UPDATE event_deliveries SET status='uncertain',ticket=NULL,expires=NULL
                WHERE consumer=? AND status='leased' AND expires<=?""", (self.name,time.time()))
            cursor = db.execute("SELECT cursor FROM event_consumers WHERE name=?", (self.name,)).fetchone()[0]
            row = db.execute("""SELECT seq,status,attempts,expires,receipt FROM event_deliveries
                WHERE consumer=? ORDER BY seq DESC LIMIT 1""",(self.name,)).fetchone()
            delivery = dict(row) if row else None
            if delivery and delivery["receipt"] is not None:
                delivery["receipt"] = json.loads(delivery["receipt"])
            return {"consumer":self.name,"cursor":cursor,"delivery":delivery}

    def finish(self, seq, ticket, receipt, *, succeeded=True):
        with self.store.transaction() as db:
            now = time.time()
            state = db.execute("SELECT * FROM event_deliveries WHERE consumer=? AND seq=?", (self.name,seq)).fetchone()
            if state is None or state["status"] != "leased" or state["ticket"] != ticket or state["expires"] <= now:
                raise Conflict("invalid or expired delivery lease")
            status = "done" if succeeded else "uncertain"
            db.execute("UPDATE event_deliveries SET status=?,ticket=NULL,expires=NULL,receipt=? WHERE consumer=? AND seq=?",
                       (status,encode(receipt),self.name,seq))
            if succeeded:
                db.execute("UPDATE event_consumers SET cursor=? WHERE name=?", (seq,self.name))

    def resolve(self, seq, *, outcome, evidence):
        """Trusted operator only. Retry is valid only after verifying no effect."""
        if outcome not in ("done","retry") or not isinstance(evidence,str) or not evidence.strip():
            raise ValueError("explicit outcome and evidence required")
        with self.store.transaction() as db:
            state = db.execute("SELECT status FROM event_deliveries WHERE consumer=? AND seq=?", (self.name,seq)).fetchone()
            if state is None or state["status"] != "uncertain":
                raise Conflict("delivery is not uncertain")
            db.execute("UPDATE event_deliveries SET status=?,receipt=? WHERE consumer=? AND seq=?",
                       (outcome,encode({"resolution":outcome,"evidence":evidence}),self.name,seq))
            if outcome == "done":
                db.execute("UPDATE event_consumers SET cursor=? WHERE name=?", (seq,self.name))

"""Bind existing on-demand claim lookup to a persisted, permitted chat request.

Trusted reply host only. No network, model registration, automatic writes,
or migration of legacy state. The model selects only offered lookup handles;
it cannot select identity, source message, time, or permission.
"""
from __future__ import annotations
from datetime import datetime, timezone
import json
import time

from .claim_chat_intake import ClaimChatIntake
from .claim_context import ScopedClaimContext
from .claim_context_handles import HandleContextRequest
from .store import Conflict


class _QueueContext(ScopedClaimContext):
    def __init__(self, queue):
        self.queue = queue
        super().__init__(queue.app, queue.native_review.vocabulary)

    def _read(self, db, **kwargs):
        # Check intake provenance in the same snapshot as the projection.
        self.queue._check_intake_mode(db)
        self.queue._state(db)
        return super()._read(db, **kwargs)


class _QueueLookup(HandleContextRequest):
    def _prepare(self, db, message, at, authorize):
        if authorize() is not True:
            raise PermissionError("context permission required")
        self.context.queue._check_intake_mode(db)
        self.context.queue._state(db)
        return super()._prepare(db, message, at, authorize)


class BoundClaimLookup:
    """One current authorized human request; never a generic memory browser."""

    def __init__(self, queue, chat_event, *, identity, authorize):
        if (not isinstance(queue, ClaimChatIntake)
            or queue.native_review is None
            or not isinstance(identity, dict)
            or identity.get("kind") != "human"
            or identity.get("id") != queue.human
            or type(chat_event) is not int or chat_event <= queue.after
            or not callable(authorize) or authorize() is not True):
            raise PermissionError("current authorized structured chat request required")
        self.queue, self.chat_event = queue, chat_event
        self.identity, self.authorize = identity, authorize
        self.source = self._source()
        self.lookup = _QueueLookup(_QueueContext(queue))
        if not self.allowed():
            raise PermissionError("context permission required")

    def _source(self):
        q = self.queue
        with q.chat.store.transaction(write=False) as db:
            q.choices._scope(db, q.room, q.human, q.identity)
            event = db.execute("SELECT * FROM events WHERE seq=?",
                               (self.chat_event,)).fetchone()
            if event is None or event["topic"] != "chat.message" or event["actor"] != q.human:
                raise PermissionError("original human message required")
            data = json.loads(event["payload"])
            if (not isinstance(data, dict) or set(data) != {"room","sender","target","message_seq"}
                or (data["room"],data["sender"],data["target"]) != (q.room,q.human,q.identity)
                or type(data["message_seq"]) is not int):
                raise PermissionError("source scope mismatch")
            msg = db.execute("SELECT * FROM chat_messages WHERE seq=?",
                             (data["message_seq"],)).fetchone()
            original = db.execute("""SELECT seq FROM events WHERE topic='chat.message'
                AND actor=? AND json_extract(payload,'$.message_seq')=? ORDER BY seq LIMIT 1""",
                (q.human,data["message_seq"])).fetchone()
            if (msg is None or original is None or original[0] != self.chat_event
                or (msg["room"],msg["sender"],msg["target"]) != (q.room,q.human,q.identity)):
                raise PermissionError("source message mismatch")
            if msg["created"] > time.time()+5 or time.time() >= msg["created"]+q.ttl:
                raise PermissionError("source expired")
            return dict(msg)

    def allowed(self):
        q = self.queue
        if (self.identity.get("kind") != "human" or self.identity.get("id") != q.human
            or self.authorize() is not True):
            return False
        try:
            return (self._source() == self.source
                    and q.choices.context_allowed(q.room,q.human,q.identity,self.source["seq"]))
        except (PermissionError, Conflict, KeyError, ValueError):
            return False

    @property
    def at(self):
        return datetime.fromtimestamp(self.source["created"], timezone.utc).isoformat()

    def prepare(self):
        return self.lookup.prepare(self.source["body"],self.at,authorize=self.allowed)

    def resolve(self, raw, *, expected_request_sha256):
        return self.lookup.resolve(raw,self.source["body"],self.at,
            expected_request_sha256=expected_request_sha256,authorize=self.allowed)

    def finish(self, raw, first_raw, *, expected_request_sha256, expected_answer_sha256):
        return self.lookup.finish(raw,first_raw,self.source["body"],self.at,
            expected_request_sha256=expected_request_sha256,
            expected_answer_sha256=expected_answer_sha256,authorize=self.allowed)

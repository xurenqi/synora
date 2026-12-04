"""Offline, reviewed legacy intake staging and pre-use rollback.

No state conversion, cursor reset, provider activation or deployment.
Only the intake table is archived; old evidence, calls and state stay intact.
"""
from __future__ import annotations
import hashlib
from contextlib import contextmanager
import json
import time

from .activation_migration import activation_lock, _table
from .chat_activation import CONSUMER
from .chat_choices import ChatChoices
from .chat_observation import ChatObservationQueue, _INTAKE_SCHEMA
from .claim_application import KIND, EMPTY
from .claim_proposal import _digest
from .scope_vocabulary_store import VocabularyStore
from .store import Conflict, encode


@contextmanager
def _checked_cutover(legacy, *, new_target, vocabulary, services_stopped=False, authorize, write=False):
    """Inspect existing trusted stores, returning metadata, never old text."""
    if (services_stopped is not True or not callable(authorize) or authorize() is not True
        or type(legacy) is not ChatObservationQueue
        or not isinstance(legacy.choices, ChatChoices)
        or not isinstance(vocabulary, VocabularyStore)):
        raise PermissionError("explicit offline cutover review required")
    if (vocabulary.identity != legacy.identity
        or vocabulary.store.path.resolve() != legacy.store.path.resolve()
        or new_target == legacy.admission.target):
        raise PermissionError("separate claim target in the same private space required")

    with activation_lock(legacy.chat.store.path, exclusive=True):
        with legacy.chat.store.transaction(write=False) as public:
            legacy.choices._scope(public, legacy.room, legacy.human, legacy.identity)
            tail = public.execute("SELECT coalesce(max(seq),0) FROM events").fetchone()[0]
            if not all(_table(public,t) for t in
                       ("chat_activation","event_consumers","event_deliveries")):
                raise Conflict("existing activation required")
            active = public.execute("SELECT * FROM chat_activation WHERE singleton=1").fetchone()
            cursor = public.execute("SELECT cursor FROM event_consumers WHERE name=?",
                                    (CONSUMER,)).fetchone()
            if (active is None or active["consumer"] != CONSUMER or cursor is None
                or cursor[0] != tail or cursor[0] < active["baseline"]):
                raise Conflict("chat queue not drained")
            if public.execute("SELECT 1 FROM event_deliveries WHERE consumer=? AND status!='done' LIMIT 1",
                              (CONSUMER,)).fetchone():
                raise Conflict("unresolved chat delivery")
            if (_table(public,"chat_live") and public.execute(
                "SELECT 1 FROM chat_live WHERE expires>? LIMIT 1",(time.time(),)).fetchone()):
                raise Conflict("live worker lease remains")
            if public.execute("""SELECT 1 FROM chat_cognition_choices c
                JOIN chat_messages m ON m.seq=c.message_seq
                LEFT JOIN chat_cognition_outcomes o ON o.event_seq=c.event_seq
                    AND o.policy_hash=c.policy_hash
                WHERE m.room=? AND m.sender=? AND m.target=?
                AND (c.status='selected' OR (c.status='captured' AND o.event_seq IS NULL))
                LIMIT 1""",(legacy.room,legacy.human,legacy.identity)).fetchone():
                raise Conflict("unresolved cognition selection")
            with legacy.store.transaction(write=write) as private:
                if _table(private,"structured_cutover_v1") or _table(private,"chat_observation_intake_legacy_v1"):
                    raise Conflict("existing cutover history requires separate review")
                legacy._check_intake_mode(private)
                if not all(_table(private,t) for t in
                           ("chat_observation_intake","cognitive_experiments","event_deliveries","model_calls")):
                    raise Conflict("existing legacy receipt schema required")
                if private.execute("SELECT 1 FROM model_calls WHERE status!='done' LIMIT 1").fetchone():
                    raise Conflict("unresolved private model call")
                if private.execute("""SELECT 1 FROM events e
                    LEFT JOIN cognitive_experiments x ON x.event_seq=e.seq
                    LEFT JOIN event_deliveries d ON d.seq=e.seq AND d.consumer='cognitive-feedback-v1'
                    WHERE e.topic='cognition.feedback.requested'
                    AND (x.receipt IS NULL OR d.status IS NULL OR d.status!='done')
                    LIMIT 1""").fetchone():
                    raise Conflict("unresolved historical feedback")
                if private.execute("""SELECT 1 FROM chat_observation_intake i
                    LEFT JOIN cognitive_experiments x ON x.event_seq=i.feedback_seq
                    LEFT JOIN event_deliveries d ON d.seq=i.feedback_seq AND d.consumer='cognitive-feedback-v1'
                    WHERE i.policy_hash!=? OR i.chat_event>?
                    OR i.status='pending'
                    OR (i.status='admitted' AND
                       (i.feedback_seq IS NULL OR x.receipt IS NULL OR d.status IS NULL OR d.status!='done'))
                    LIMIT 1""",(legacy.policy_hash,tail)).fetchone():
                    raise Conflict("unresolved or foreign legacy intake")
                old = legacy.store._block(private.execute("SELECT * FROM blocks WHERE id=?",
                    (legacy.admission.target,)).fetchone())
                new = legacy.store._block(private.execute("SELECT * FROM blocks WHERE id=?",
                    (new_target,)).fetchone())
                genesis = private.execute("SELECT snapshot FROM revisions WHERE block_id=? AND revision=1",
                                           (new_target,)).fetchone()
                if (old["kind"] != "state" or new["kind"] != KIND or new["body"] != ""
                    or new["attrs"] != EMPTY or new["revision"] != 1 or new["parent"] is not None
                    or genesis is None or json.loads(genesis[0]) != new):
                    raise Conflict("fresh dedicated structured genesis required")
                history = vocabulary._load(private)
                digest = hashlib.sha256()
                count = 0
                for row in private.execute("SELECT * FROM chat_observation_intake ORDER BY chat_event"):
                    digest.update(encode(dict(row)).encode("utf-8")+b"\n")
                    count += 1
                plan = {"state":"preflight_only","chat_boundary":tail,
                        "activation_fingerprint":active["fingerprint"],
                        "legacy_policy_hash":legacy.policy_hash,
                        "legacy_choice_policy_hash":legacy.choices.policy_hash,
                        "legacy_target":old["id"],"legacy_revision":old["revision"],
                        "legacy_state_sha256":_digest(old),
                        "legacy_rows":count,"legacy_intake_sha256":digest.hexdigest(),
                        "new_target":new_target,"new_state_sha256":_digest(new),
                        "vocabulary_head":history.head(),"automatic_import":False}
                if authorize() is not True:
                    raise PermissionError("cutover review revoked")
                yield public,private,{**plan,"review_digest":_digest(plan)}


def preview_cutover(legacy, *, new_target, vocabulary, services_stopped=False, authorize):
    with _checked_cutover(legacy,new_target=new_target,vocabulary=vocabulary,
                          services_stopped=services_stopped,authorize=authorize) as (_,__,plan):
        return plan


def stage_cutover(legacy, *, new_target, vocabulary, review_digest,
                  services_stopped=False, approved=False, authorize):
    """Archive the old intake under the same fence and reviewed snapshot.

    Does not start a worker or enable model access. The new queue must have
    the exact fresh boundary and matching room, owner, AI and target.
    """
    if approved is not True:
        raise PermissionError("explicit migration approval required")
    with _checked_cutover(legacy,new_target=new_target,vocabulary=vocabulary,
                          services_stopped=services_stopped,authorize=authorize,
                          write=True) as (_,db,plan):
        if review_digest!=plan["review_digest"]:
            raise Conflict("exact current preflight approval required")
        # Reject unknown schema dependencies rather than rewrite their references.
        for row in db.execute("SELECT name,sql FROM sqlite_master WHERE type IN ('table','view','trigger') AND sql IS NOT NULL"):
            if row["name"]!="chat_observation_intake" and "chat_observation_intake" in row["sql"].lower():
                raise Conflict("unknown intake schema dependency")
        db.execute("ALTER TABLE chat_observation_intake RENAME TO chat_observation_intake_legacy_v1")
        db.execute(_INTAKE_SCHEMA)
        db.execute("""CREATE TABLE structured_cutover_v1(
            singleton INTEGER PRIMARY KEY CHECK(singleton=1),
            status TEXT NOT NULL CHECK(status IN ('staged','rolled_back')),
            room TEXT NOT NULL,human TEXT NOT NULL,identity TEXT NOT NULL,
            new_target TEXT NOT NULL,boundary INTEGER NOT NULL,
            plan TEXT NOT NULL,stage_event INTEGER NOT NULL REFERENCES events(seq))""")
        if authorize() is not True:
            raise PermissionError("migration authorization revoked")
        event=legacy.store._event(db,"cognition.cutover.staged",
             {"review_digest":review_digest,"chat_boundary":plan["chat_boundary"]},"operator")
        db.execute("INSERT INTO structured_cutover_v1 VALUES(1,'staged',?,?,?,?,?,?,?)",
            (legacy.room,legacy.human,legacy.identity,new_target,plan["chat_boundary"],encode(plan),event))
        return {"state":"staged","review_digest":review_digest,"stage_event":event,
                "chat_boundary":plan["chat_boundary"],"legacy_rows":plan["legacy_rows"]}


def rollback_unused_cutover(legacy, *, review_digest, services_stopped=False,
                            approved=False, authorize):
    """Restore the original table only before any subsequent chat/private work.

    Never drop a new claim, receipt, model call or subsequent message.
    The audit event and transition receipt are preserved.
    """
    if (services_stopped is not True or approved is not True
        or not callable(authorize) or authorize() is not True
        or type(legacy) is not ChatObservationQueue):
        raise PermissionError("explicit offline rollback approval required")
    with activation_lock(legacy.chat.store.path,exclusive=True):
        with legacy.chat.store.transaction(write=False) as public:
            with legacy.store.transaction() as db:
                if not _table(db,"structured_cutover_v1") or not _table(db,"chat_observation_intake_legacy_v1"):
                    raise Conflict("staged cutover required")
                row=db.execute("SELECT * FROM structured_cutover_v1 WHERE singleton=1").fetchone()
                if row is None or row["status"]!="staged":
                    raise Conflict("staged cutover required")
                plan=json.loads(row["plan"])
                if (review_digest!=plan["review_digest"]
                    or _digest({k:v for k,v in plan.items() if k!="review_digest"})!=review_digest
                    or legacy.policy_hash!=plan["legacy_policy_hash"]
                    or legacy.admission.target!=plan["legacy_target"]
                    or (legacy.room,legacy.human,legacy.identity)!=(row["room"],row["human"],row["identity"])):
                    raise Conflict("cutover approval mismatch")
                if (public.execute("SELECT coalesce(max(seq),0) FROM events").fetchone()[0]!=row["boundary"]
                    or db.execute("SELECT coalesce(max(seq),0) FROM events").fetchone()[0]!=row["stage_event"]
                    or db.execute("SELECT 1 FROM chat_observation_intake LIMIT 1").fetchone()):
                    raise Conflict("new work exists; unused rollback refused")
                if (_table(public,"chat_live") and public.execute(
                    "SELECT 1 FROM chat_live WHERE expires>? LIMIT 1",(time.time(),)).fetchone()):
                    raise Conflict("live worker lease remains")
                digest=hashlib.sha256();count=0
                for old in db.execute("SELECT * FROM chat_observation_intake_legacy_v1 ORDER BY chat_event"):
                    digest.update(encode(dict(old)).encode("utf-8")+b"\n");count+=1
                if count!=plan["legacy_rows"] or digest.hexdigest()!=plan["legacy_intake_sha256"]:
                    raise Conflict("legacy archive changed")
                for key,expected in ((plan["legacy_target"],plan["legacy_state_sha256"]),
                                     (plan["new_target"],plan["new_state_sha256"])):
                    current=legacy.store._block(db.execute("SELECT * FROM blocks WHERE id=?",(key,)).fetchone())
                    if _digest(current)!=expected:
                        raise Conflict("cognition state changed")
                if authorize() is not True:
                    raise PermissionError("rollback authorization revoked")
                db.execute("DROP TABLE chat_observation_intake")
                db.execute("ALTER TABLE chat_observation_intake_legacy_v1 RENAME TO chat_observation_intake")
                event=legacy.store._event(db,"cognition.cutover.rolled_back",
                       {"review_digest":review_digest,"stage_event":row["stage_event"]},"operator")
                db.execute("UPDATE structured_cutover_v1 SET status='rolled_back' WHERE singleton=1")
                return {"state":"rolled_back","review_digest":review_digest,"event":event}

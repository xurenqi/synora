"""Read-only preflight for an explicitly reviewed legacy-to-claims cutover.

No table rename, state conversion, cursor reset, activation or deployment.
The old state and history are retained. A future migration must repeat
these checks under the same exclusive process fence before any write.
"""
from __future__ import annotations
import hashlib
import json
import time

from .activation_migration import activation_lock, _table
from .chat_activation import CONSUMER
from .chat_choices import ChatChoices
from .chat_observation import ChatObservationQueue
from .claim_application import KIND, EMPTY
from .claim_proposal import _digest
from .scope_vocabulary_store import VocabularyStore
from .store import Conflict, encode


def preview_cutover(legacy, *, new_target, vocabulary, services_stopped=False, authorize):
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
            with legacy.store.transaction(write=False) as private:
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
                return {**plan,"review_digest":_digest(plan)}

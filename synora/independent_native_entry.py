"""Trusted integration entry for separately authorized independent inference.

Not a public API, registered tool, worker or scheduler. The caller must
authenticate the owner and provide the dedicated live authorization check.
Never use this entry to resume an expired or previously blocked trial.
"""
from __future__ import annotations
from .claim_chat_intake import ClaimChatIntake
from .model_setup import ModelSetup
from .store import Conflict


def infer_independent(queue, chat_event, setup, *, identity, authorize,
                      allow_network=False):
    if (not isinstance(queue, ClaimChatIntake)
        or not isinstance(setup, ModelSetup)
        or type(chat_event) is not int or chat_event <= 0
        or not isinstance(identity, dict)
        or identity.get("id") != queue.human
        or not setup.authorized(identity)
        or not callable(authorize) or allow_network is not True
        or authorize() is not True):
        raise PermissionError("verified owner and independent inference grant required")

    # Obtain the source from the persisted intake, not a caller-supplied prompt.
    with queue.store.transaction(write=False) as db:
        row, admission = queue._native_row(db, chat_event)
        case, _, fingerprint = queue.native._request(db, admission)
        source = row["evidence_event"]
        event = admission["admission_seq"]

    def allowed():
        if not setup.authorized(identity) or authorize() is not True:
            return False
        try:
            with queue.store.transaction(write=False) as db:
                row, admission = queue._native_row(db, chat_event)
                if (row["evidence_event"] != source
                    or admission["admission_seq"] != event
                    or admission["receipt"] is not None):
                    return False
                _, _, current = queue.native._request(db, admission)
                return current == fingerprint
        except (PermissionError, Conflict, KeyError):
            return False

    complete = setup.native_completion(
        case, identity=identity, authorize=allowed, allow_network=True,
        prompt_variant=queue.native.prompt_variant)
    # Existing source approval, durable ledger, review and publication remain
    # authoritative. This function only obtains a proposal; it never applies it.
    return queue.infer_native(chat_event, complete, authorize=allowed)

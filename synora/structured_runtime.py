"""One bounded step of the existing structured cognition lifecycle.

The worker owns capture/admission and the separate reviewer owns approval.
This trusted integration never auto-applies proposals, resends unknown
effects, activates a provider or starts another queue.
"""
from .independent_native_release import IndependentNativeRelease


def poll_native_once(release, *, identity, allow_network=False):
    if not isinstance(release, IndependentNativeRelease):
        raise TypeError("explicit independent release required")
    if (not isinstance(identity, dict) or not release.setup.authorized(identity)
        or identity.get("id") != release.queue.human):
        raise PermissionError("owner required")

    queue = release.queue
    task = queue.next_review()
    if task is None:
        return {"state":"idle"}
    event = task["chat_event"]
    if allow_network is not True or not release.allowed(identity,event):
        return {"state":"disabled","chat_event":event}

    status = queue.native_status(event)
    if status["terminal"] is not None:
        return {"state":"terminal","chat_event":event}
    call = status["call_status"]
    if call == "done":
        return {"state":"review_required","chat_event":event,
                "proposal_status":status["proposal_status"]}
    if call in ("pending","uncertain"):
        return {"state":"reconciliation_required","chat_event":event,
                "call_status":call}
    if call != "not_started":
        raise ValueError("unknown native call state")

    result = release.infer(event,identity=identity,allow_network=True)
    # Existing durable call and review receipts remain the source of truth.
    return {"state":"inference_returned","chat_event":event,
            "call_status":result["status"]}

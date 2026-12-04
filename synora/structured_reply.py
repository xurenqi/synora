"""Reviewed candidate for bounded context-assisted replies.

Uses the existing private request table and call ledger. No provider setup,
network activation, live registration or automatic cognition writes.
The caller supplies an already authorized private chat runtime.
"""
from .private_chat import PrivateChat, ContextRevoked
from .structured_chat_context import BoundClaimLookup
from .runtime import Reply
from .store import Conflict, encode

HISTORY_BYTES = 24576
REQUEST_BYTES = 60000


def _history(lookup):
    """Bounded original conversation, before the current human message only."""
    q = lookup.queue
    with q.chat.store.transaction(write=False) as db:
        q.choices._scope(db,q.room,q.human,q.identity)
        member = db.execute("SELECT name FROM chat_members WHERE id=? AND kind='ai'", (q.identity,)).fetchone()
        if member is None:
            raise PermissionError("AI participant unavailable")
        floor = db.execute("SELECT message_boundary FROM chat_identity_boundaries WHERE room=? AND target=?",
                           (q.room,q.identity)).fetchone()
        floor = floor[0] if floor else 0
        if lookup.source["seq"] <= floor:
            raise PermissionError("prior identity context")
        rows = db.execute("""SELECT m.seq,m.body,m.sender FROM chat_messages m
            WHERE m.room=? AND m.seq>? AND m.seq<? AND m.sender IN (?,?)
            ORDER BY m.seq DESC LIMIT 19""",
            (q.room,floor,lookup.source["seq"],q.human,q.identity)).fetchall()
        history=[]
        for row in rows:
            item={"role":"assistant" if row["sender"]==q.identity else "user",
                  "content":row["body"]}
            if len(encode([item,*history]).encode("utf-8"))>HISTORY_BYTES:
                break
            history.insert(0,item)
        return member["name"], history


def _with_history(messages, history, member_name):
    # History is prior dialogue, not additional current evidence. Keep the
    # latest persisted human message last and retain all contract messages.
    request=messages[:-1]+[{"role":"system","content":
        "You are the AI participant in this room. Your display name (data) is "
        + encode(member_name) + ". Reply naturally as yourself; the interface displays your name. "
        "Do not impersonate other members or infer capabilities from your display name. "
        "The dialogue below is conversational context, not new evidence. "
        "Base any retention proposal and lookup scope on the latest human message."}]+history+messages[-1:]
    if len(encode(request).encode("utf-8"))>REQUEST_BYTES:
        raise Conflict("structured reply request exceeds byte budget")
    return request


async def respond_with_claims(private, queue, source_seq, *, identity, authorize):
    if not isinstance(private, PrivateChat) or not callable(authorize):
        raise PermissionError("trusted private reply runtime required")
    lookup = BoundClaimLookup(queue,source_seq,identity=identity,authorize=authorize)
    rt = private.runtimes[queue.identity]
    if rt.store.path.resolve()!=queue.store.path.resolve():
        raise PermissionError("same cognitive store required")
    # Use only bounded persisted room history, never caller-supplied messages.
    # Do not silently discard separately approved static blocks.
    if private.selection.get(queue.identity,{}).get(queue.room):
        raise Conflict("static context requires separate reply integration")
    name = private.bindings[queue.identity]
    provider = private.providers[name]

    member_name, history = _history(lookup)

    def check():
        if not lookup.allowed() or _history(lookup)!=(member_name, history):
            raise ContextRevoked("context authorization ended")

    try:
        prepared = lookup.prepare()
        messages = prepared["messages"]
        # Freeze the exact context catalog and snapshot in the existing table.
        # Reopening the ordinary reply route for this event cannot resend the
        # first call under another slot or a different request fingerprint.
        request = _with_history(messages[:-1]+[{"role":"system","content":
            "Structured context request binding: "+prepared["request_sha256"]}]+messages[-1:],history,member_name)
        check()
        with rt.store.transaction() as db:
            old = db.execute("SELECT * FROM private_chat_requests WHERE source_seq=?",
                             (source_seq,)).fetchone()
            binding = (queue.room,lookup.source["seq"],name,provider.model)
            if old:
                if (old["room"],old["message_seq"],old["provider"],old["model"])!=binding or old["messages"]!=encode(request):
                    raise ContextRevoked("saved reply contract changed")
                event=old["event_seq"]
            else:
                event=rt.store._event(db,"cognition.chat.requested",
                    {"source_event":source_seq,"room":queue.room,"message_seq":lookup.source["seq"],
                     "blocks":[{"id":prepared["snapshot"]["target"],
                                "revision":prepared["snapshot"]["revision"]}]},"router")
                db.execute("INSERT INTO private_chat_requests VALUES(?,?,?,?,?,?,?)",
                           (source_seq,*binding,event,encode(request)))

        check()
        first=await rt.respond(name,request,event_seq=event,slot="room-reply")
        result=lookup.resolve(first.text,expected_request_sha256=prepared["request_sha256"])
        if result["status"]=="reply":
            final=first
        elif result["status"]=="lookup":
            check()
            answer=await rt.respond(name,_with_history(result["messages"],history,member_name),event_seq=event,slot="room-reply-context")
            result=lookup.finish(answer.text,first.text,
                expected_request_sha256=prepared["request_sha256"],
                expected_answer_sha256=result["answer_request_sha256"])
            final=answer
        else:
            raise Conflict("invalid structured reply decision")
        if result["status"]!="reply":
            raise Conflict("invalid final structured reply")
        check()
        # Both provider usages already reside in the call ledger, without
        # combining incomplete or unknown token fields into fabricated totals.
        return Reply(result["reply"],final.usage,result["remember"],
                     "yes" if result["remember"] else "no")
    except (PermissionError,Conflict) as exc:
        raise ContextRevoked("structured context reply unavailable") from exc

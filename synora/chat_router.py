"""Opt-in, bounded human-to-AI room routing; never reply to AI messages."""
from __future__ import annotations
from .store import Conflict
from .private_chat import ContextRevoked
from .chat_identity import ensure_schema, reply_body

class ChatRouter:
    def __init__(self,chat,runtime,bindings,*,private=None,live=None):
        if chat.store.path.resolve()!=runtime.store.path.resolve():
            raise ValueError("router and runtime must share a store")
        self.chat,self.runtime,self.bindings=chat,runtime,dict(bindings)
        self.private,self.live=private,live
        self.autonomy=None
        self.structured_queue=None
        self.structured_authorize=None
        with chat.store.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS chat_routes(
                event_seq INTEGER PRIMARY KEY REFERENCES events(seq),
                target TEXT NOT NULL REFERENCES chat_members(id),
                provider TEXT NOT NULL, model TEXT NOT NULL,
                reply_seq INTEGER REFERENCES chat_messages(seq))""")
            db.execute("""CREATE TABLE IF NOT EXISTS chat_context_denials(
                event_seq INTEGER PRIMARY KEY REFERENCES chat_routes(event_seq))""")
            ensure_schema(db)

    def bind_structured(self,queue,*,authorize):
        """Explicit reviewed host binding; no provider activation or migration."""
        from .claim_chat_intake import ClaimChatIntake
        if (not isinstance(queue,ClaimChatIntake) or queue.native_review is None
            or self.private is None or not callable(authorize)
            or queue.chat.store.path.resolve()!=self.chat.store.path.resolve()
            or queue.identity not in self.private.runtimes
            or self.private.runtimes[queue.identity].store.path.resolve()!=queue.store.path.resolve()
            or self.private.selection.get(queue.identity,{}).get(queue.room)
            or getattr(self,"feedback",None) is not None):
            raise PermissionError("explicit compatible structured host required")
        with queue.store.transaction(write=False) as db:
            queue._check_intake_mode(db)
            queue._state(db)
        self.structured_queue=queue
        self.structured_authorize=authorize
        self.chat_observations=queue
        self.autonomy=queue.choices.autonomy
        self.private.autonomy=self.autonomy

    async def handle(self,event):
        # Never trust the event object as authority; resolve persisted event and message.
        seq=event["seq"]
        if type(seq) is not int or seq<1:
            raise ValueError("invalid event sequence")
        records=self.chat.store.events(after=seq-1,limit=1)
        if not records or records[0]["seq"]!=seq or records[0]["topic"]!="chat.message":
            return {"skipped":"not a chat event"}
        payload=records[0]["payload"]
        with self.chat.store.transaction() as db:
            m=db.execute("""SELECT x.*,s.kind AS sender_kind,t.kind AS target_kind,t.name AS target_name
                FROM chat_messages x JOIN chat_members s ON s.id=x.sender
                LEFT JOIN chat_members t ON t.id=x.target WHERE x.seq=?""",
                (payload.get("message_seq"),)).fetchone()
            if m is None or m["room"]!=payload.get("room") or m["sender"]!=payload.get("sender") or m["target"]!=payload.get("target"):
                raise Conflict("invalid chat event")
            target=m["target"]
            if m["sender_kind"]!="human" or m["target_kind"]!="ai":
                return {"skipped":"not an explicit human AI request"}
            route=db.execute("SELECT * FROM chat_routes WHERE event_seq=?",(seq,)).fetchone()
            if route and route["reply_seq"] is not None:
                return {"reply_seq":route["reply_seq"]}
            if db.execute("SELECT 1 FROM chat_context_denials WHERE event_seq=?",(seq,)).fetchone():
                return {"skipped":"cognitive context revoked"}
            # A removed member's queued request is no longer authorized. No inference.
            if not all(db.execute("SELECT 1 FROM chat_memberships WHERE room=? AND member=?",
                                  (m["room"],member)).fetchone() for member in (m["sender"],target)):
                return {"skipped":"membership revoked"}
            name=self.bindings.get(target)
            if name is None:
                return {"skipped":"AI not connected"}
            provider=self.runtime.providers[name]
            if route and (route["provider"]!=name or route["model"]!=provider.model or route["target"]!=target):
                raise Conflict("route binding changed")
            if route is None:
                db.execute("INSERT INTO chat_routes VALUES(?,?,?,?,NULL)",(seq,target,name,provider.model))
            boundary=db.execute("SELECT message_boundary FROM chat_identity_boundaries WHERE room=? AND target=?",(m["room"],target)).fetchone()
            floor=boundary[0] if boundary else 0
            if m["seq"]<=floor:
                return {"skipped":"prior identity context"}
            # History is bounded by identity cutover and triggering message.
            rows=db.execute("""SELECT x.seq,x.body,x.sender,s.name FROM chat_messages x
                JOIN chat_members s ON s.id=x.sender WHERE x.room=? AND x.seq>? AND x.seq<=?
                ORDER BY x.seq DESC LIMIT 20""",(m["room"],floor,m["seq"])).fetchall()
            room,message_seq,requester=m["room"],m["seq"],m["sender"]
            target_name=m["target_name"]
            table=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='chat_cognition_context'").fetchone()
            auto_table=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='chat_autonomy_requests'").fetchone()
            if self.autonomy is None and auto_table and db.execute("SELECT 1 FROM chat_autonomy_requests WHERE event_seq=?",(seq,)).fetchone():
                db.execute("INSERT OR IGNORE INTO chat_context_denials VALUES(?)",(seq,))
                return {"skipped":"cognitive context revoked"}
            autonomous=bool(self.autonomy and self.autonomy.plan(db,seq,m,new_route=route is None))
            scoped_reply=autonomous or bool(table and db.execute("SELECT 1 FROM chat_cognition_context WHERE message_seq=?",(message_seq,)).fetchone())
        messages=[]
        remaining=16000
        for row in rows:
            content=row["body"] if row["sender"]==target else row["name"]+": "+row["body"]
            if len(content)>remaining:
                content=content[:remaining]
            if not content:
                break
            messages.append({"role":"assistant" if row["sender"]==target else "user","content":content})
            remaining-=len(content)
            if remaining<=0:
                break
        messages.reverse()
        if self.live is not None and not self.live.active(target):
            return {"skipped":"AI unavailable before inference"}
        structured=self.structured_queue is not None and scoped_reply
        if structured:
            q=self.structured_queue
            identity={"kind":"human","id":requester}
            def allowed():
                return ((room,requester,target)==(q.room,q.human,q.identity)
                        and seq>q.after and self.structured_authorize(identity,seq) is True
                        and (not autonomous or self.autonomy.allowed(seq)))
            try:
                from .structured_reply import respond_with_claims
                reply=await respond_with_claims(self.private,q,seq,identity=identity,authorize=allowed)
            except PermissionError:
                with self.chat.store.transaction() as db:
                    db.execute("INSERT OR IGNORE INTO chat_context_denials VALUES(?)",(seq,))
                return {"skipped":"cognitive context revoked"}
        elif self.private is not None:
            try:
                reply=await self.private.respond(target,room,message_seq,seq,target_name,messages,requester=requester,autonomous=autonomous)
            except ContextRevoked:
                with self.chat.store.transaction() as db:
                    db.execute("INSERT OR IGNORE INTO chat_context_denials VALUES(?)",(seq,))
                return {"skipped":"cognitive context revoked"}
        else:
            reply=await self.runtime.respond(name,messages,event_seq=seq,slot="room-reply")
        def publish_check(db):
            if autonomous:
                self.autonomy.publish_check(db,seq)
            if structured:
                q=self.structured_queue
                q.choices._scope(db,room,requester,target)
                if not allowed() or not q.choices.context_allowed(room,requester,target,message_seq):
                    raise PermissionError("structured context revoked before publication")
        # Posting is separately idempotent. No automatic target on an AI reply.
        try:
            posted=self.chat.send(room,target,reply_body(reply.text,target_name),"ai-event-"+str(seq),message_seq,
                required_member=requester,exact_members=(requester,target) if scoped_reply else None,
                publish_check=publish_check if autonomous or structured else None)
        except PermissionError:
            if not autonomous and not structured:raise
            with self.chat.store.transaction() as db:
                db.execute("INSERT OR IGNORE INTO chat_context_denials VALUES(?)",(seq,))
            return {"skipped":"cognitive context revoked"}
        with self.chat.store.transaction() as db:
            db.execute("UPDATE chat_routes SET reply_seq=? WHERE event_seq=?",(posted["seq"],seq))
            if autonomous:self.autonomy.complete(db,seq,reply.remember,reply.decision_detail)
        return {"reply_seq":posted["seq"]}

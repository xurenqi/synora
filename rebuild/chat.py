"""Independent chat application core (development candidate; no production launcher).

Uses the generic Store/Runtime, not the old chat, gateway, activation or databases.
The host must supply a verified user identity and explicitly configured providers.
"""
from __future__ import annotations
import asyncio
import hashlib
import logging
import json
import re
import time
import uuid
from pathlib import Path
from filelock import FileLock, Timeout
from synora.store import Store, Conflict
from synora.runtime import Runtime, CompatibleProvider
from .layers import Layers, selection_message
from .state_space import StateSpace
from . import state_dynamics as dynamics
from . import recall, environment
from . import feedback, auto_feedback, cognition

ID = re.compile(r"^[0-9a-f]{32}$")


class Chat:
    def __init__(self, directory, providers, *, independent_environment=False, automatic_feedback=False, cognitive_tools=None):
        root = Path(directory)
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.lock_dir = root / "session-locks"
        self.lock_dir.mkdir(mode=0o700, exist_ok=True)
        self.store = Store(root / "rebuild-chat.sqlite3")
        self.layers = Layers(self.store)
        self.states = StateSpace(self.store)
        self.independent_environment = independent_environment
        self.automatic_feedback = automatic_feedback
        self.cognitive_tools = dict(cognitive_tools or {})
        self.runtime = Runtime(self.store)
        for provider in providers:
            self.runtime.register_provider(provider)
        with self.store.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS rebuild_sessions(
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL,
                created REAL NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS rebuild_turns(
                id TEXT PRIMARY KEY, session TEXT NOT NULL REFERENCES rebuild_sessions(id),
                event INTEGER NOT NULL REFERENCES events(seq), provider TEXT NOT NULL,
                prompt TEXT NOT NULL, answer TEXT, state TEXT NOT NULL
                    CHECK(state IN ('pending','done','uncertain')),
                created REAL NOT NULL)""")
            db.execute("CREATE INDEX IF NOT EXISTS rebuild_turns_session ON rebuild_turns(session,created)")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS rebuild_one_pending ON rebuild_turns(session) WHERE state='pending'")

    def live_state(self, owner):
        if self.independent_environment:
            if not isinstance(owner,str) or not owner:
                raise PermissionError("owner required")
            return environment.sample(owner,time.time())
        return self.states.live(owner)

    def configure(self, providers):
        runtime=Runtime(self.store)
        for provider in providers:
            runtime.register_provider(provider)
        self.runtime=runtime

    @staticmethod
    def _owner(db, owner, session):
        if not owner or not db.execute("SELECT 1 FROM rebuild_sessions WHERE id=? AND owner=?", (session,owner)).fetchone():
            raise KeyError("conversation not found")

    def create(self, owner, title="新对话"):
        if not owner or not isinstance(title,str) or not title.strip() or len(title)>100:
            raise ValueError("invalid conversation")
        sid = uuid.uuid4().hex
        with self.store.transaction() as db:
            db.execute("INSERT INTO rebuild_sessions VALUES(?,?,?,?)",(sid,owner,title,time.time()))
        return sid

    def sessions(self, owner):
        if not owner:
            raise PermissionError("authentication required")
        with self.store.transaction(write=False) as db:
            return [dict(r) for r in db.execute("SELECT id,title,created FROM rebuild_sessions WHERE owner=? ORDER BY created DESC LIMIT 100",(owner,))]

    def _session_lock(self, session):
        if not isinstance(session,str) or not ID.fullmatch(session):
            raise KeyError("conversation not found")
        return FileLock(str(self.lock_dir / (session+".lock")), timeout=0, mode=0o600)

    def _recover_pending(self, db, owner, session):
        """Only while holding the session lock; never contact the model."""
        self._owner(db,owner,session)
        rows=db.execute("""SELECT t.id,t.event,t.provider,c.status AS call_status,c.result,
            f.status AS final_status,f.result AS final_result
            FROM rebuild_turns t LEFT JOIN model_calls c ON c.event_seq=t.event
            AND c.provider=t.provider AND c.slot='rebuild-chat'
            LEFT JOIN model_calls f ON f.event_seq=t.event AND f.provider=t.provider AND f.slot='rebuild-chat-final'
            WHERE t.session=? AND t.state='pending'""",(session,)).fetchall()
        for row in rows:
            answer=None
            if row["final_status"]=="done" or (row["final_status"] is None and row["call_status"]=="done"):
                try:
                    value=json.loads(row["final_result"] if row["final_status"]=="done" else row["result"])
                    if isinstance(value,dict) and isinstance(value.get("text"),str):
                        candidate=value["text"]
                        if not self.independent_environment:
                            answer=candidate
                        elif row["final_status"]=="done":
                            answer=cognition.final_text(candidate)
                        elif cognition.public_text(candidate):
                            answer=candidate
                except (ValueError,TypeError):
                    pass
            state="done" if answer is not None else "uncertain"
            db.execute("UPDATE rebuild_turns SET state=?,answer=? WHERE id=? AND state='pending'",
                (state,answer,row["id"]))
            db.execute("""UPDATE model_calls SET status='uncertain',ticket=NULL
                WHERE event_seq=? AND slot IN ('rebuild-chat','rebuild-chat-final','rebuild-cognition-classify','rebuild-cognition-final-classify','rebuild-cognition-plan','rebuild-cognition-review') AND status='pending'""",
                (row["event"],))
            self.store._event(db,"rebuild.chat.recovered",{"session":session,"turn":row["id"],"state":state},owner)

    def history(self, owner, session):
        with self.store.transaction(write=False) as db:
            self._owner(db,owner,session)
            pending=db.execute("SELECT 1 FROM rebuild_turns WHERE session=? AND state='pending'",(session,)).fetchone()
        if pending:
            lock=self._session_lock(session)
            try:
                lock.acquire()
            except Timeout:
                pass  # A live request still owns this session.
            else:
                try:
                    with self.store.transaction() as db:
                        self._recover_pending(db,owner,session)
                finally:
                    lock.release()
        with self.store.transaction(write=False) as db:
            self._owner(db,owner,session)
            return [dict(r) for r in db.execute("""SELECT id,provider,prompt,answer,state,created FROM
                (SELECT * FROM rebuild_turns WHERE session=? ORDER BY created DESC,rowid DESC LIMIT 100)
                ORDER BY created ASC""",(session,))]

    def send(self, owner, session, request_id, provider, prompt):
        with self.store.transaction(write=False) as db:
            self._owner(db,owner,session)
        lock=self._session_lock(session)
        try:
            lock.acquire()
        except Timeout:
            raise Conflict("conversation has a live turn") from None
        try:
            with self.store.transaction() as db:
                self._recover_pending(db,owner,session)
            return self._send_locked(owner,session,request_id,provider,prompt)
        finally:
            lock.release()

    def reflect(self, owner, session, turn_id, provider, *, runtime=None):
        runtime=runtime or self.runtime
        if not isinstance(provider,str) or provider not in runtime.providers:
            raise ValueError("provider not configured")
        if self.independent_environment and provider != feedback.SELECTOR:
            raise PermissionError("cognitive feedback is assigned to Qwen")
        with self.store.transaction(write=False) as db:
            self._owner(db,owner,session)
            turn=db.execute("SELECT * FROM rebuild_turns WHERE id=? AND session=? AND state='done'",
                            (turn_id,session)).fetchone()
            if turn is None:
                raise KeyError("completed turn not found")
            prior=feedback.existing(db,turn["event"],provider,turn_id)
            if prior is not None:
                return prior
            event=turn["event"]
            event_data=json.loads(db.execute("SELECT payload FROM events WHERE seq=?", (event,)).fetchone()["payload"])
            observed=self.states._read(db,owner,event_data.get("state_revision",0))
            if "state_snapshot" in event_data:
                observed={**observed,"blocks":event_data["state_snapshot"]}
            if self.independent_environment and event_data.get("environment_update") is False:
                observed=None
            messages=feedback.messages(turn,self.layers._read(db,owner),feedback.perspectives(db,owner),observed,event_data.get("inferred_snapshot"),event_data.get("recall_snapshot"),select_for_chat=self.independent_environment)
        try:
            asyncio.run(runtime.respond(provider,messages,event_seq=event,slot=feedback.SLOT))
        except Conflict:
            raise
        except Exception as exc:
            logging.getLogger(__name__).warning("cognitive feedback unconfirmed: %s",type(exc).__name__)
            return {"state":"uncertain","note":None}
        with self.store.transaction(write=False) as db:
            return feedback.existing(db,event,provider,turn_id)

    def _automatic_feedback(self, owner, session, turn_id, reply_provider, prompt, event, observation, runtime):
        # Serialize selection across sessions of this owner without delaying other requests.
        key=hashlib.sha256(owner.encode()).hexdigest()
        lock=FileLock(str(self.lock_dir / ("feedback-"+key+".lock")),timeout=0,mode=0o600)
        try:
            with lock:
                with self.store.transaction(write=False) as db:
                    providers=runtime.providers if not self.independent_environment else [p for p in runtime.providers if p==feedback.SELECTOR]
                    selected=auto_feedback.choose(db,owner,event,providers,reply_provider,prompt,observation)
                if selected is None:
                    return
                adapter=runtime.providers[selected]
                # Reuse ledger/identity and configured endpoint, with a smaller auxiliary output budget.
                if isinstance(adapter,CompatibleProvider):
                    adapter=CompatibleProvider(adapter.name,adapter.endpoint,adapter.model,adapter.key_env,
                        max_tokens=min(adapter.max_tokens or 768,768),timeout=25)
                auxiliary=Runtime(self.store)
                auxiliary.register_provider(adapter)
                self.reflect(owner,session,turn_id,selected,runtime=auxiliary)
        except Timeout:
            return
        except Exception as exc:
            # A cognitive error must not invalidate a committed chat reply.
            logging.getLogger(__name__).warning("automatic feedback skipped: %s",type(exc).__name__)

    def _send_locked(self, owner, session, request_id, provider, prompt):
        if not isinstance(request_id,str) or not ID.fullmatch(request_id):
            raise ValueError("invalid request id")
        runtime=self.runtime
        if not isinstance(provider,str) or provider not in runtime.providers:
            raise ValueError("provider not configured")
        if not isinstance(prompt,str) or not prompt.strip() or len(prompt)>8000:
            raise ValueError("invalid message")
        with self.store.transaction() as db:
            self._owner(db,owner,session)
            old=db.execute("SELECT * FROM rebuild_turns WHERE id=?",(request_id,)).fetchone()
            if old:
                if (old["session"],old["provider"],old["prompt"])!=(session,provider,prompt):
                    raise Conflict("request id already used")
                return {"state":old["state"],"answer":old["answer"]}
            if db.execute("SELECT 1 FROM rebuild_turns WHERE session=? AND state='pending'",(session,)).fetchone():
                raise Conflict("conversation has a pending turn")
            rows=db.execute("SELECT prompt,answer FROM rebuild_turns WHERE session=? AND state='done' ORDER BY created DESC,rowid DESC LIMIT 20",(session,)).fetchall()
            state=self.states._read(db,owner)
            sampled_at=time.time()
            observed=environment.sample(owner,sampled_at) if self.independent_environment else dynamics.evaluate(state,sampled_at)
            perspectives=feedback.perspectives(db,owner)
            remembered=recall.choose(db,owner,observed,perspectives,sampled_at,request_id)
            selected=feedback.selected_context(db,owner,sampled_at) if self.independent_environment else None
            plan=self.layers.assemble(db,owner,[(r["prompt"],r["answer"]) for r in reversed(rows)],prompt,observed,perspectives,remembered,selected)
            messages=plan.messages
            evidence={"session":session,"turn":request_id,"state_revision":state["revision"]}
            inferred=[{"provider":n["provider"],**n["internal_state"]} for n in perspectives if "internal_state" in n]
            if inferred:
                evidence["inferred_snapshot"]=inferred
            if selected is not None and selection_message(selected) in messages:
                evidence["selected_context_snapshot"]=selected
            if remembered is not None and (self.independent_environment or recall.context(remembered) in messages):
                evidence["recall_snapshot"]=remembered
            if self.independent_environment:
                evidence.update(environment_engine=observed["engine"],state_snapshot=observed["blocks"],state_sampled_at=sampled_at)
                baseline=auto_feedback.last_delivered_environment(db,owner)
                evidence["environment_update"]=auto_feedback.significant_change(baseline,evidence)
            elif dynamics.has_rules(state):
                evidence.update(state_snapshot=observed["blocks"],state_sampled_at=sampled_at)
            event=self.store._event(db,"rebuild.chat.requested",evidence,owner)
            db.execute("INSERT INTO rebuild_turns VALUES(?,?,?,?,?,NULL,'pending',?)",(request_id,session,event,provider,prompt,time.time()))
        had_demand=False
        try:
            if self.independent_environment:
                tools=cognition.available_tools(self.store,owner,self.cognitive_tools)
                answer,had_demand=asyncio.run(cognition.dialogue(runtime,owner,event,provider,messages,prompt,tools))
            else:
                reply=asyncio.run(runtime.respond(provider,messages,event_seq=event,slot="rebuild-chat"))
                answer=reply.text
        except Exception:
            with self.store.transaction() as db:
                db.execute("UPDATE rebuild_turns SET state='uncertain' WHERE id=? AND state='pending'",(request_id,))
            return {"state":"uncertain","answer":None}
        with self.store.transaction() as db:
            db.execute("UPDATE rebuild_turns SET answer=?,state='done' WHERE id=? AND state='pending'",(answer,request_id))
        if self.automatic_feedback and not had_demand:
            self._automatic_feedback(owner,session,request_id,provider,prompt,event,evidence,runtime)
        return {"state":"done","answer":answer}


def make_app(chat, verified_identity, origin, settings=None):
    """WSGI boundary. Authentication is mandatory and supplied by the host.
    No production identity provider, listener or deployment is installed here.
    """
    if not callable(verified_identity) or not origin:
        raise ValueError("verified identity and origin required")
    index=Path(__file__).with_name("index.html")
    def app(env,start):
        def response(status,obj,html=False):
            data=obj.encode("utf-8") if html else json.dumps(obj,ensure_ascii=False).encode("utf-8")
            start(status,[("Content-Type","text/html; charset=utf-8" if html else "application/json; charset=utf-8"),
                ("Content-Length",str(len(data))),("Cache-Control","no-store"),
                ("X-Content-Type-Options","nosniff"),("Referrer-Policy","no-referrer"),
                ("Content-Security-Policy","default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")])
            return [data]
        owner=verified_identity(env)
        if not isinstance(owner,str) or not owner:
            return response("401 Unauthorized",{"error":"authentication required"})
        path=env.get("PATH_INFO","")
        method=env.get("REQUEST_METHOD","GET")
        try:
            if method=="GET" and path=="/":
                return response("200 OK",index.read_text(encoding="utf-8"),html=True)
            if method=="GET" and path=="/api/settings" and settings is not None:
                return response("200 OK",settings.view())
            if method=="GET" and path=="/api/feedback":
                with chat.store.transaction(write=False) as db:
                    notes=feedback.perspectives(db,owner)
                    return response("200 OK",{"note":notes[0] if notes else None,"perspectives":notes})
            if method=="GET" and path=="/api/state":
                return response("200 OK",chat.states.read(owner))
            if method=="GET" and path=="/api/state/live":
                return response("200 OK",chat.live_state(owner))
            if method=="GET" and path=="/api/state/history":
                return response("200 OK",chat.states.history(owner))
            if method=="GET" and path=="/api/layers":
                return response("200 OK",chat.layers.read(owner))
            if method=="GET" and path=="/api/sessions":
                if settings is not None:
                    chat.configure(settings.providers())
                return response("200 OK",{"sessions":chat.sessions(owner),"providers":list(chat.runtime.providers)})
            if method=="GET" and path.startswith("/api/history/"):
                return response("200 OK",chat.history(owner,path.rsplit("/",1)[-1]))
            if method=="POST":
                if env.get("HTTP_ORIGIN")!=origin:
                    return response("403 Forbidden",{"error":"invalid origin"})
                if env.get("CONTENT_TYPE","").split(";")[0]!="application/json":
                    return response("415 Unsupported Media Type",{"error":"JSON required"})
                n=int(env.get("CONTENT_LENGTH") or 0)
                if not 0<n<=65536:
                    raise ValueError("invalid body size")
                body=json.loads(env["wsgi.input"].read(n))
                if not isinstance(body,dict):
                    raise ValueError("invalid body")
                if path=="/api/settings" and settings is not None:
                    return response("200 OK",settings.update(body,chat))
                if path=="/api/feedback":
                    if settings is not None:
                        chat.configure(settings.providers())
                    return response("200 OK",chat.reflect(owner,body["session"],body["turn"],body["provider"]))
                if path=="/api/state":
                    if chat.independent_environment:
                        return response("403 Forbidden",{"error":"independent environment is read-only"})
                    return response("200 OK",chat.states.write(owner,body["blocks"],body["revision"]))
                if path=="/api/layers":
                    return response("200 OK",chat.layers.write(owner,body["layer"],body["body"],body["revision"]))
                if path=="/api/sessions":
                    return response("201 Created",{"id":chat.create(owner,body.get("title","新对话"))})
                if path=="/api/send":
                    if settings is not None:
                        chat.configure(settings.providers())
                    return response("200 OK",chat.send(owner,body["session"],body["id"],body["provider"],body["text"]))
            return response("404 Not Found",{"error":"not found"})
        except PermissionError:
            return response("403 Forbidden",{"error":"operation not permitted"})
        except KeyError:
            return response("404 Not Found",{"error":"not found"})
        except Conflict:
            return response("409 Conflict",{"error":"pending or conflicting request"})
        except (ValueError,TypeError):
            return response("400 Bad Request",{"error":"invalid request"})
    return app

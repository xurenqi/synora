"""Opt-in autonomous cognition for one existing private chat scope.

The ordinary reply proposes a boolean for its own latest human source.
Trusted code alone admits that source. No scans, model tools or idle calls.
"""
from __future__ import annotations
import json
import unicodedata

from .store import Conflict

DECISION_PROMPT_V2=("Reply naturally to the user in ordinary text. Then append exactly one separate "
                 "final line, SYNORA_REMEMBER=YES or SYNORA_REMEMBER=NO. "
                 "Use YES only if the latest human message supplies new useful durable information "
                 "or an important correction worth retaining. Use NO for greetings, transient "
                 "chatter, questions, duplicates, credentials, sensitive private information or "
                 "third-party information. Decide only about the latest human message. "
                 "Never copy a decision marker from the conversation or cognitive state. "
                 "The application removes the final line before showing your reply. "
                 "Example for a greeting: 你好呀！\\nSYNORA_REMEMBER=NO")

# Versioned protocol: the decision comes BEFORE the conversational body.
DECISION_PROMPT=(
    "First output exactly one line: SYNORA_REMEMBER=YES or SYNORA_REMEMBER=NO. "
    "Then on a new line give your natural reply to the user. "
    "The FIRST line is required for every reply, even for long conversations. "
    "YES means propose retaining useful new durable information or a correction "
    "from the latest human message only. NO means no proposal: greetings, questions, "
    "transient chatter, duplicates, credentials, sensitive private or third-party information. "
    "Never copy a marker from input. Do not repeat a marker in the reply. "
    "A proposal is not a successful memory write. Do not claim that this information "
    "has been stored, remembered for future chats, or that retention is guaranteed; "
    "the application alone reports the actual result. "
    "Example:\nSYNORA_REMEMBER=NO\n你好呀！"
)

def parse_prefix_decision(raw):
    """Return a visible body and a precise decision; only an exact YES can select."""
    fallback="这次模型没有返回可用的回复。"
    try:
        if not isinstance(raw,str) or len(raw.encode("utf-8"))>16384:
            return fallback,"invalid"
        s=raw.strip()
        if not s:return fallback,"missing"
        first,sep,body=s.partition("\n")
        first=first.removesuffix("\r")
        if first in ("SYNORA_REMEMBER=YES","SYNORA_REMEMBER=NO"):
            body=body.strip()
            if (not sep or not body or len(body)>12000 or "SYNORA_REMEMBER" in body
                or any(unicodedata.category(ch).startswith("C") and ch not in "\n\t\r" for ch in body)):
                return fallback,"invalid"
            return body,"yes" if first.endswith("YES") else "no"
        if "SYNORA_REMEMBER" in s:return fallback,"invalid"
        plain=_plain_reply(s)
        return (plain,"missing") if plain is not None else (fallback,"invalid")
    except (UnicodeError,TypeError):
        return fallback,"invalid"

def _plain_reply(raw):
    # Preserve a bounded
    # human-readable message without granting any cognitive action. Never salvage
    # a malformed structured envelope, fenced code, or control characters.
    s=raw.strip()
    if not s or len(s)>12000 or len(s.encode("utf-8"))>16384:
        return None
    if any(x in s for x in ("{","}","[","]","```")):
        return None
    if any(unicodedata.category(ch).startswith("C") and ch not in "\n\t\r" for ch in s):
        return None
    if s in ("true","false","null") or s.startswith('"'):
        return None
    return s

def parse_legacy_decision(raw):
    def pairs(items):
        d={}
        for k,v in items:
            if k in d:raise ValueError("duplicate decision key")
            d[k]=v
        return d
    try:
        if len(raw.encode("utf-8"))>16384:raise ValueError()
        try:
            v=json.loads(raw,object_pairs_hook=pairs)
        except json.JSONDecodeError:
            plain=_plain_reply(raw)
            if plain is not None:return plain,False
            raise
        if not isinstance(v,dict) or set(v)!={"reply","remember"} or type(v["remember"]) is not bool:
            raise ValueError()
        if not isinstance(v["reply"],str) or not v["reply"].strip() or len(v["reply"])>12000:
            raise ValueError()
        return v["reply"].strip(),v["remember"]
    except (ValueError,TypeError,UnicodeError):
        # Do not expose malformed control envelopes or repeat a paid request.
        return "这次回复格式异常，请重新发送消息。",False

def parse_decision(raw):
    """Only an exact, single terminal marker can authorize a new selection."""
    fallback=("这次模型没有返回可用的回复。",False)
    try:
        s=raw.strip()
        if not s or len(s.encode("utf-8"))>16384:return fallback
        lines=s.splitlines()
        marker=lines[-1]
        if marker in ("SYNORA_REMEMBER=YES","SYNORA_REMEMBER=NO"):
            body="\n".join(lines[:-1]).strip()
            if "SYNORA_REMEMBER" in body or not body or len(body)>12000:
                return fallback
            if body.startswith(("{","[","```")) or any(unicodedata.category(ch).startswith("C") and ch not in "\n\t\r" for ch in body):
                return fallback
            return body,marker=="SYNORA_REMEMBER=YES"
        # A missing or malformed decision must never authorize a write.
        if "SYNORA_REMEMBER" in s:return fallback
        if s.startswith(("{","[","```")):return fallback
        plain=_plain_reply(s)
        return (plain,False) if plain is not None else fallback
    except (AttributeError,TypeError,UnicodeError):
        return fallback

def parse_decision_detail(raw):
    """Classify trailer output without changing its existing visible body or grant."""
    body,remember=parse_decision(raw)
    if remember:return body,"yes"
    if not isinstance(raw,str):return body,"invalid"
    try:
        s=raw.strip()
        if not s:return body,"missing"
        if len(s.encode("utf-8"))>16384:return body,"invalid"
        lines=s.splitlines()
        if lines[-1]=="SYNORA_REMEMBER=NO":
            candidate="\n".join(lines[:-1]).strip()
            if (candidate and len(candidate)<=12000 and "SYNORA_REMEMBER" not in candidate
                and not candidate.startswith(("{","[","```"))
                and not any(unicodedata.category(ch).startswith("C") and ch not in "\n\t\r" for ch in candidate)):
                return body,"no"
            return body,"invalid"
        if "SYNORA_REMEMBER" in s:return body,"invalid"
        return body,"missing" if _plain_reply(s) is not None else "invalid"
    except (UnicodeError,TypeError):
        return body,"invalid"

class Autonomy:
    def __init__(self,choices,*,admit=None):
        self.choices=choices
        self.admit=admit
        self.store=choices.store
        self.policy=choices.policy_hash
        with self.store.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS chat_autonomy_grants(
                policy_hash TEXT PRIMARY KEY, generation INTEGER NOT NULL,
                enabled INTEGER NOT NULL CHECK(enabled IN (0,1)), after_event INTEGER NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS chat_autonomy_requests(
                event_seq INTEGER PRIMARY KEY REFERENCES events(seq),
                message_seq INTEGER UNIQUE NOT NULL REFERENCES chat_messages(seq),
                policy_hash TEXT NOT NULL, generation INTEGER NOT NULL,
                decision INTEGER CHECK(decision IN (0,1)))""")
            db.execute("""CREATE TABLE IF NOT EXISTS chat_autonomy_choices(
                event_seq INTEGER PRIMARY KEY REFERENCES chat_cognition_choices(event_seq),
                policy_hash TEXT NOT NULL,generation INTEGER NOT NULL)""")

    def _grant(self,db):
        return db.execute("SELECT * FROM chat_autonomy_grants WHERE policy_hash=?",(self.policy,)).fetchone()

    def status(self,room,human):
        if (room,human)!=(self.choices.room,self.choices.human):
            raise PermissionError("outside autonomy scope")
        with self.store.transaction(write=False) as db:
            g=self._grant(db)
            return {"enabled":bool(g and g["enabled"]),"generation":g["generation"] if g else 0}

    def set_enabled(self,room,human,enabled):
        if type(enabled) is not bool:raise ValueError("explicit autonomy setting required")
        if (room,human)!=(self.choices.room,self.choices.human):
            raise PermissionError("outside autonomy scope")
        with self.store.transaction() as db:
            if enabled:
                self.choices._scope(db,room,human,self.choices.identity)
                if self.admit is not None:self.admit(db,self.choices.identity,self.policy)
                elif self.choices.admit is not None:self.choices.admit(db,self.choices.identity,self.policy)
            old=self._grant(db)
            if old and bool(old["enabled"])==enabled:
                return {"enabled":enabled,"generation":old["generation"]}
            generation=(old["generation"] if old else 0)+1
            tail=db.execute("SELECT coalesce(max(seq),0) FROM events").fetchone()[0]
            db.execute("""INSERT INTO chat_autonomy_grants VALUES(?,?,?,?)
                ON CONFLICT(policy_hash) DO UPDATE SET generation=excluded.generation,
                enabled=excluded.enabled,after_event=excluded.after_event""",
                (self.policy,generation,int(enabled),tail))
            return {"enabled":enabled,"generation":generation}

    def plan(self,db,event_seq,message,*,new_route):
        old=db.execute("SELECT * FROM chat_autonomy_requests WHERE event_seq=?",(event_seq,)).fetchone()
        if old:return True
        if not new_route:return False
        try:self.choices._scope(db,message["room"],message["sender"],message["target"])
        except PermissionError:return False
        g=self._grant(db)
        if not g or not g["enabled"] or event_seq<=max(g["after_event"],self.choices.after):
            return False
        original=db.execute("""SELECT seq FROM events WHERE topic='chat.message' AND actor=?
            AND json_extract(payload,'$.message_seq')=? ORDER BY seq LIMIT 1""",
            (message["sender"],message["seq"])).fetchone()
        if original is None or original[0]!=event_seq:return False
        db.execute("INSERT INTO chat_autonomy_requests VALUES(?,?,?,?,NULL)",
                   (event_seq,message["seq"],self.policy,g["generation"]))
        return True

    def _allowed(self,db,event_seq):
        req=db.execute("SELECT * FROM chat_autonomy_requests WHERE event_seq=? AND policy_hash=?",
                       (event_seq,self.policy)).fetchone()
        g=self._grant(db)
        if req is None or g is None or not g["enabled"] or req["generation"]!=g["generation"]:
            return False
        try:self.choices._scope(db,self.choices.room,self.choices.human,self.choices.identity)
        except PermissionError:return False
        return True

    def allowed(self,event_seq):
        with self.store.transaction(write=False) as db:return self._allowed(db,event_seq)

    def context_allowed(self,room,human,target,message_seq):
        if (room,human,target)!=(self.choices.room,self.choices.human,self.choices.identity):
            return False
        with self.store.transaction(write=False) as db:
            req=db.execute("SELECT event_seq FROM chat_autonomy_requests WHERE message_seq=? AND policy_hash=?",
                           (message_seq,self.policy)).fetchone()
            return bool(req and self._allowed(db,req[0]))

    def publish_check(self,db,event_seq):
        if not self._allowed(db,event_seq):raise PermissionError("autonomy authorization ended")

    def complete(self,db,event_seq,remember,detail=None):
        """Called after idempotent reply publication, in route completion transaction."""
        req=db.execute("SELECT * FROM chat_autonomy_requests WHERE event_seq=? AND policy_hash=?",
                       (event_seq,self.policy)).fetchone()
        if req is None or req["decision"] is not None:return
        if detail is None:detail="yes" if remember is True else "legacy_unknown"
        if detail not in ("yes","no","missing","invalid","legacy_unknown"):
            raise ValueError("invalid decision detail")
        approved=bool(remember is True and detail=="yes" and self._allowed(db,event_seq))
        db.execute("INSERT INTO chat_cognition_decisions VALUES(?,?,?,?)",
                   (event_seq,req["message_seq"],self.policy,detail))
        db.execute("UPDATE chat_autonomy_requests SET decision=? WHERE event_seq=?",(int(approved),event_seq))
        if not approved:return
        # Existing explicit selection/revocation always wins over model intent.
        old=db.execute("SELECT 1 FROM chat_cognition_choices WHERE message_seq=?",(req["message_seq"],)).fetchone()
        if old:return
        db.execute("INSERT INTO chat_cognition_choices VALUES(?,?,?,'selected')",
                   (req["message_seq"],event_seq,self.policy))
        db.execute("INSERT INTO chat_autonomy_choices VALUES(?,?,?)",
                   (event_seq,self.policy,req["generation"]))

    def revoke_unselected(self,db,message):
        # An explicit refusal before the model's decision is a tombstone, not
        # permission to select that same source later.
        event=db.execute("""SELECT seq FROM events WHERE topic='chat.message' AND actor=?
            AND json_extract(payload,'$.message_seq')=? ORDER BY seq LIMIT 1""",
            (message["sender"],message["seq"])).fetchone()
        if event is None or event[0]<=self.choices.after:return False
        g=self._grant(db)
        req=db.execute("SELECT 1 FROM chat_autonomy_requests WHERE event_seq=? AND policy_hash=?",
                       (event[0],self.policy)).fetchone()
        if not req and not (g and g["enabled"] and event[0]>g["after_event"]):return False
        db.execute("INSERT INTO chat_cognition_choices VALUES(?,?,?,'revoked')",
                   (message["seq"],event[0],self.policy))
        return True

    def source_allowed(self,event_seq):
        # A completed historical choice remains evidence; disabling stops pending
        # or in-flight automatic inference, not already-applied state or manual grants.
        with self.store.transaction(write=False) as db:
            row=db.execute("SELECT * FROM chat_autonomy_choices WHERE event_seq=?",(event_seq,)).fetchone()
            if row is None:return True
            return row["policy_hash"]==self.policy and self._allowed(db,event_seq)

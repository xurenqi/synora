"""Room-scoped messaging, trusted operator provisioning and bearer sessions."""
from __future__ import annotations
import hashlib
import secrets
import time
import uuid
from .store import Conflict

def text(value, limit):
    if not isinstance(value,str) or not value.strip() or len(value)>limit:
        raise ValueError("invalid text")
    return value.strip()

class Chat:
    def __init__(self, store):
        self.store=store
        with store.transaction() as db:
            for ddl in (
                """CREATE TABLE IF NOT EXISTS chat_members(
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('human','ai')))""",
                """CREATE TABLE IF NOT EXISTS chat_rooms(
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, created REAL NOT NULL)""",
                """CREATE TABLE IF NOT EXISTS chat_memberships(
                    room TEXT REFERENCES chat_rooms(id), member TEXT REFERENCES chat_members(id),
                    PRIMARY KEY(room,member))""",
                """CREATE TABLE IF NOT EXISTS chat_sessions(
                    digest TEXT PRIMARY KEY, member TEXT NOT NULL REFERENCES chat_members(id), expires REAL NOT NULL)""",
                """CREATE TABLE IF NOT EXISTS chat_messages(
                    seq INTEGER PRIMARY KEY AUTOINCREMENT, room TEXT NOT NULL REFERENCES chat_rooms(id),
                    sender TEXT NOT NULL REFERENCES chat_members(id), body TEXT NOT NULL, request TEXT NOT NULL,
                    reply_to INTEGER REFERENCES chat_messages(seq), created REAL NOT NULL,
                    UNIQUE(room,sender,request))""",
                "CREATE INDEX IF NOT EXISTS chat_room_seq ON chat_messages(room,seq)"
            ):
                db.execute(ddl)
            db.execute("""CREATE TABLE IF NOT EXISTS chat_reads(
                room TEXT NOT NULL, member TEXT NOT NULL, seq INTEGER NOT NULL,
                PRIMARY KEY(room,member), FOREIGN KEY(room,member) REFERENCES chat_memberships(room,member) ON DELETE CASCADE)""")
            db.execute("""CREATE TABLE IF NOT EXISTS chat_room_owners(
                room TEXT PRIMARY KEY, member TEXT NOT NULL,
                FOREIGN KEY(room,member) REFERENCES chat_memberships(room,member))""")
            db.execute("""CREATE TABLE IF NOT EXISTS chat_invites(
                id TEXT PRIMARY KEY, room TEXT NOT NULL REFERENCES chat_rooms(id),
                inviter TEXT NOT NULL REFERENCES chat_members(id), target TEXT NOT NULL REFERENCES chat_members(id),
                created REAL NOT NULL, expires REAL NOT NULL,
                state TEXT NOT NULL CHECK(state IN ('pending','accepted','declined','revoked','expired')))""")
            db.execute("CREATE INDEX IF NOT EXISTS chat_invite_target ON chat_invites(target,state,expires)")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS chat_invite_pending ON chat_invites(room,target) WHERE state='pending'")
            if "target" not in {r["name"] for r in db.execute("PRAGMA table_info(chat_messages)")}:
                db.execute("ALTER TABLE chat_messages ADD COLUMN target TEXT REFERENCES chat_members(id)")

    def member(self,name,kind="human"):
        name=text(name,80)
        if kind not in ("human","ai"):
            raise ValueError("invalid member kind")
        key=uuid.uuid4().hex
        with self.store.transaction() as db:
            db.execute("INSERT INTO chat_members VALUES(?,?,?)",(key,name,kind))
        return key

    def room(self,name,members):
        name=text(name,100)
        if not members or len(members)>100:
            raise ValueError("room members required")
        key=uuid.uuid4().hex
        with self.store.transaction() as db:
            db.execute("INSERT INTO chat_rooms VALUES(?,?,?)",(key,name,time.time()))
            db.executemany("INSERT INTO chat_memberships VALUES(?,?)",[(key,m) for m in set(members)])
        return key

    @staticmethod
    def _human(db,member):
        if db.execute("SELECT 1 FROM chat_members WHERE id=? AND kind='human'",(member,)).fetchone() is None:
            raise PermissionError("human member required")

    @staticmethod
    def _owner(db,room,member):
        if db.execute("SELECT 1 FROM chat_room_owners WHERE room=? AND member=?",(room,member)).fetchone() is None:
            raise PermissionError("room owner required")

    def claim_room(self,room,member):
        """Trusted operator only: assign ownership explicitly to a human room member."""
        with self.store.transaction() as db:
            self._check(db,room,member)
            self._human(db,member)
            old=db.execute("SELECT member FROM chat_room_owners WHERE room=?",(room,)).fetchone()
            if old:
                if old["member"]!=member:
                    raise Conflict("room already has an owner")
                return
            db.execute("INSERT INTO chat_room_owners VALUES(?,?)",(room,member))

    def create_room(self,member,name,request):
        name=text(name,100)
        if not isinstance(request,str) or len(request)!=32 or any(c not in "0123456789abcdef" for c in request):
            raise ValueError("invalid creation request")
        # A caller-provided random request identifies the room; collisions never grant membership.
        with self.store.transaction() as db:
            self._human(db,member)
            old=db.execute("SELECT name FROM chat_rooms WHERE id=?",(request,)).fetchone()
            if old:
                self._owner(db,request,member)
                return {"id":request,"name":old["name"]}
            if db.execute("SELECT count(*) FROM chat_room_owners WHERE member=?",(member,)).fetchone()[0]>=100:
                raise Conflict("room limit reached")
            db.execute("INSERT INTO chat_rooms VALUES(?,?,?)",(request,name,time.time()))
            db.execute("INSERT INTO chat_memberships VALUES(?,?)",(request,member))
            db.execute("INSERT INTO chat_room_owners VALUES(?,?)",(request,member))
            return {"id":request,"name":name}

    def rename_room(self,room,member,name):
        name=text(name,100)
        with self.store.transaction() as db:
            self._owner(db,room,member)
            db.execute("UPDATE chat_rooms SET name=? WHERE id=?",(name,room))
            return {"id":room,"name":name}

    def invite(self,room,member,target):
        if not isinstance(target,str) or len(target)!=32 or any(c not in "0123456789abcdef" for c in target):
            raise ValueError("invalid member ID")
        with self.store.transaction() as db:
            self._owner(db,room,member)
            self._human(db,target)
            if db.execute("SELECT 1 FROM chat_memberships WHERE room=? AND member=?",(room,target)).fetchone():
                raise Conflict("already a member")
            now=time.time()
            db.execute("UPDATE chat_invites SET state='expired' WHERE room=? AND state='pending' AND expires<=?",(room,now))
            prior=db.execute("SELECT id FROM chat_invites WHERE room=? AND target=? AND state='pending'",(room,target)).fetchone()
            if prior:
                return {"id":prior["id"]}
            if db.execute("SELECT count(*) FROM chat_invites WHERE room=? AND state='pending'",(room,)).fetchone()[0]>=100:
                raise Conflict("pending invite limit reached")
            key=uuid.uuid4().hex
            db.execute("INSERT INTO chat_invites VALUES(?,?,?,?,?,?,?)",(key,room,member,target,now,now+7*86400,"pending"))
            return {"id":key}

    def invitations(self,member):
        with self.store.transaction(write=False) as db:
            self._human(db,member)
            return [dict(r) for r in db.execute("""SELECT i.id,i.room,i.created,i.expires,
                r.name AS room_name,m.name AS inviter_name,
                CASE WHEN i.target=? THEN 'incoming' ELSE 'outgoing' END AS direction
                FROM chat_invites i JOIN chat_rooms r ON r.id=i.room
                JOIN chat_members m ON m.id=i.inviter
                WHERE i.state='pending' AND i.expires>? AND (i.target=? OR i.inviter=?)
                ORDER BY i.created DESC LIMIT 200""",(member,time.time(),member,member))]

    def decide_invite(self,member,key,decision):
        if decision not in ("accepted","declined","revoked") or not isinstance(key,str):
            raise ValueError("invalid invite decision")
        with self.store.transaction() as db:
            i=db.execute("SELECT * FROM chat_invites WHERE id=?",(key,)).fetchone()
            if i is None:
                raise PermissionError("invite unavailable")
            if decision=="revoked":
                self._owner(db,i["room"],member)
            elif i["target"]!=member:
                raise PermissionError("invite unavailable")
            if i["state"]==decision:
                return {"ok":True}
            if i["state"]!="pending" or i["expires"]<=time.time():
                raise Conflict("invite no longer pending")
            self._owner(db,i["room"],i["inviter"])
            if decision=="accepted":
                self._human(db,member)
                if db.execute("SELECT count(*) FROM chat_memberships WHERE room=?",(i["room"],)).fetchone()[0]>=100:
                    raise Conflict("room member limit reached")
                db.execute("INSERT OR IGNORE INTO chat_memberships VALUES(?,?)",(i["room"],member))
            db.execute("UPDATE chat_invites SET state=? WHERE id=?",(decision,key))
            return {"ok":True}

    def kick_member(self,room,member,target):
        with self.store.transaction() as db:
            self._owner(db,room,member)
            if target==member:
                raise Conflict("owner cannot remove self")
            db.execute("DELETE FROM chat_memberships WHERE room=? AND member=?",(room,target))
            db.execute("UPDATE chat_invites SET state='revoked' WHERE room=? AND target=? AND state='pending'",(room,target))
            return {"ok":True}

    def leave_room(self,room,member):
        with self.store.transaction() as db:
            if db.execute("SELECT 1 FROM chat_room_owners WHERE room=? AND member=?",(room,member)).fetchone():
                raise Conflict("owner cannot leave without transfer")
            self._check(db,room,member)
            db.execute("DELETE FROM chat_memberships WHERE room=? AND member=?",(room,member))
            return {"ok":True}

    def add_member(self,room,member):
        with self.store.transaction() as db:
            db.execute("INSERT OR IGNORE INTO chat_memberships VALUES(?,?)",(room,member))

    def remove_member(self,room,member):
        with self.store.transaction() as db:
            db.execute("DELETE FROM chat_memberships WHERE room=? AND member=?",(room,member))

    def issue_session(self,member,hours=24):
        if type(hours) is not int or not 1<=hours<=168:
            raise ValueError("invalid session lifetime")
        token=secrets.token_urlsafe(32)
        with self.store.transaction() as db:
            db.execute("INSERT INTO chat_sessions VALUES(?,?,?)",
                       (hashlib.sha256(token.encode()).hexdigest(),member,time.time()+hours*3600))
        return token

    def revoke_session(self,token):
        with self.store.transaction() as db:
            db.execute("DELETE FROM chat_sessions WHERE digest=?",(hashlib.sha256(token.encode()).hexdigest(),))

    def authenticate(self,token):
        if not isinstance(token,str) or not 32<=len(token)<=128:
            raise PermissionError("authentication required")
        with self.store.transaction(write=False) as db:
            row=db.execute("""SELECT m.id,m.name,m.kind FROM chat_sessions s JOIN chat_members m ON m.id=s.member
                WHERE s.digest=? AND s.expires>?""",(hashlib.sha256(token.encode()).hexdigest(),time.time())).fetchone()
            if row is None:
                raise PermissionError("invalid session")
            return dict(row)

    @staticmethod
    def _check(db,room,member):
        if db.execute("SELECT 1 FROM chat_memberships WHERE room=? AND member=?",(room,member)).fetchone() is None:
            raise PermissionError("room membership required")

    def rooms(self,member):
        with self.store.transaction(write=False) as db:
            return [dict(r) for r in db.execute("""SELECT r.id,r.name,
                (SELECT count(*) FROM chat_memberships WHERE room=r.id) AS member_count,
                (o.member=m.member) AS is_owner, x.seq AS last_seq, x.created AS last_created,
                substr(x.body,1,160) AS last_body, author.name AS last_sender,
                (SELECT count(*) FROM chat_messages n WHERE n.room=r.id AND n.sender<>m.member
                    AND n.seq>coalesce(rd.seq,0)) AS unread
                FROM chat_rooms r JOIN chat_memberships m ON m.room=r.id
                LEFT JOIN chat_room_owners o ON o.room=r.id
                LEFT JOIN chat_reads rd ON rd.room=r.id AND rd.member=m.member
                LEFT JOIN chat_messages x ON x.seq=(SELECT max(seq) FROM chat_messages WHERE room=r.id)
                LEFT JOIN chat_members author ON author.id=x.sender
                WHERE m.member=? ORDER BY coalesce(x.created,r.created) DESC,r.id""",(member,))]

    def mark_read(self,room,member,seq):
        if type(seq) is not int or seq<1:
            raise ValueError("invalid read cursor")
        with self.store.transaction() as db:
            self._check(db,room,member)
            if db.execute("SELECT 1 FROM chat_messages WHERE seq=? AND room=?",(seq,room)).fetchone() is None:
                raise ValueError("read cursor must refer to this room")
            db.execute("""INSERT INTO chat_reads(room,member,seq) VALUES(?,?,?)
                ON CONFLICT(room,member) DO UPDATE SET seq=max(chat_reads.seq,excluded.seq)""",(room,member,seq))
            return {"ok":True}

    def rename(self,member,name):
        name=text(name,80)
        with self.store.transaction() as db:
            if db.execute("UPDATE chat_members SET name=? WHERE id=? AND kind='human'",(name,member)).rowcount!=1:
                raise PermissionError("human profile required")
            return dict(db.execute("SELECT id,name,kind FROM chat_members WHERE id=?",(member,)).fetchone())

    def members(self,room,member):
        with self.store.transaction(write=False) as db:
            self._check(db,room,member)
            return [dict(r) for r in db.execute("""SELECT m.id,m.name,m.kind,coalesce(o.member=m.id,0) AS is_owner FROM chat_members m
                JOIN chat_memberships x ON x.member=m.id LEFT JOIN chat_room_owners o ON o.room=x.room WHERE x.room=? ORDER BY m.name,m.id""",(room,))]

    def send(self,room,sender,body,request,reply_to=None,*,target=None,required_member=None,admit=None,context_choice=None,exact_members=None,publish_check=None):
        body=text(body,12000)
        request=text(request,128)
        if reply_to is not None and (type(reply_to) is not int or reply_to<1):
            raise ValueError("invalid reply")
        with self.store.transaction() as db:
            self._check(db,room,sender)
            if required_member is not None:
                self._check(db,room,required_member)
            if exact_members is not None and {r[0] for r in db.execute('SELECT member FROM chat_memberships WHERE room=?',(room,))}!=set(exact_members):
                raise PermissionError('private reply audience changed')
            if publish_check is not None:publish_check(db)
            if target is not None:
                if not isinstance(target,str):
                    raise ValueError("invalid target")
                self._check(db,room,target)
                kind=db.execute("SELECT kind FROM chat_members WHERE id=?",(sender,)).fetchone()[0]
                target_kind=db.execute("SELECT kind FROM chat_members WHERE id=?",(target,)).fetchone()[0]
                if kind!="human" or target_kind!="ai":
                    raise PermissionError("only humans may explicitly request an AI reply")
            old=db.execute("SELECT * FROM chat_messages WHERE room=? AND sender=? AND request=?",(room,sender,request)).fetchone()
            if old:
                if old["body"]!=body or old["reply_to"]!=reply_to or old["target"]!=target:
                    raise Conflict("request reused with different message")
                if context_choice is not None:
                    context_choice(db,old["seq"],True)
                else:
                    table=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='chat_cognition_context'").fetchone()
                    if table and db.execute("SELECT 1 FROM chat_cognition_context WHERE message_seq=?",(old["seq"],)).fetchone():
                        raise Conflict("request reused with changed context choice")
                return dict(old)
            if target is not None and admit is not None:
                admit(db,target)
            if reply_to is not None and db.execute("SELECT 1 FROM chat_messages WHERE seq=? AND room=?",(reply_to,room)).fetchone() is None:
                raise ValueError("reply must refer to this room")
            now=time.time()
            seq=db.execute("INSERT INTO chat_messages(room,sender,body,request,reply_to,created,target) VALUES(?,?,?,?,?,?,?)",
                       (room,sender,body,request,reply_to,now,target)).lastrowid
            if context_choice is not None:
                context_choice(db,seq,False)
            # Message and event commit together. No model call here.
            self.store._event(db,"chat.message",{"room":room,"message_seq":seq,"sender":sender,"target":target},sender)
            return dict(db.execute("SELECT * FROM chat_messages WHERE seq=?",(seq,)).fetchone())

    def history(self,room,member,after=None,before=None,limit=100):
        if type(limit) is not int or not 1<=limit<=200 or (after is not None and before is not None):
            raise ValueError("invalid pagination")
        for cursor in (after,before):
            if cursor is not None and (type(cursor) is not int or cursor<0):
                raise ValueError("invalid cursor")
        with self.store.transaction(write=False) as db:
            self._check(db,room,member)
            query="""SELECT x.seq,x.room,x.sender,x.body,x.reply_to,x.created,x.target,m.name,m.kind FROM chat_messages x
                JOIN chat_members m ON m.id=x.sender WHERE x.room=?"""
            params=[room]
            if after is not None:
                query+=" AND x.seq>? ORDER BY x.seq ASC"
                params.append(after)
            else:
                if before is not None:
                    query+=" AND x.seq<?"
                    params.append(before)
                query+=" ORDER BY x.seq DESC"
            rows=[dict(r) for r in db.execute(query+" LIMIT ?",(*params,limit))]
            return rows if after is not None else rows[::-1]

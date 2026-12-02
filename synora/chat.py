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
                x.seq AS last_seq, x.created AS last_created,
                substr(x.body,1,160) AS last_body, author.name AS last_sender,
                (SELECT count(*) FROM chat_messages n WHERE n.room=r.id AND n.sender<>m.member
                    AND n.seq>coalesce(rd.seq,0)) AS unread
                FROM chat_rooms r JOIN chat_memberships m ON m.room=r.id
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
            return [dict(r) for r in db.execute("""SELECT m.id,m.name,m.kind FROM chat_members m
                JOIN chat_memberships x ON x.member=m.id WHERE x.room=? ORDER BY m.name,m.id""",(room,))]

    def send(self,room,sender,body,request,reply_to=None,*,target=None):
        body=text(body,12000)
        request=text(request,128)
        if reply_to is not None and (type(reply_to) is not int or reply_to<1):
            raise ValueError("invalid reply")
        with self.store.transaction() as db:
            self._check(db,room,sender)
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
                return dict(old)
            if reply_to is not None and db.execute("SELECT 1 FROM chat_messages WHERE seq=? AND room=?",(reply_to,room)).fetchone() is None:
                raise ValueError("reply must refer to this room")
            now=time.time()
            seq=db.execute("INSERT INTO chat_messages(room,sender,body,request,reply_to,created,target) VALUES(?,?,?,?,?,?,?)",
                       (room,sender,body,request,reply_to,now,target)).lastrowid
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

"""Trusted offline identity cutover; preserve messages, receipts and cognitive IDs."""
from .store import Conflict
from .chat import text

def ensure_schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS chat_identity_boundaries(
        room TEXT NOT NULL REFERENCES chat_rooms(id),
        target TEXT NOT NULL REFERENCES chat_members(id),
        message_boundary INTEGER NOT NULL,
        PRIMARY KEY(room,target))""")
    db.execute("""CREATE TABLE IF NOT EXISTS chat_identity_changes(
        target TEXT PRIMARY KEY REFERENCES chat_members(id),
        old_name TEXT NOT NULL,new_name TEXT NOT NULL,event_boundary INTEGER NOT NULL)""")

def cutover(chat,target,expected_name,new_name):
    """Call offline with Web, worker and other trusted producers stopped."""
    new_name=text(new_name,80)
    with chat.store.transaction() as db:
        ensure_schema(db)
        member=db.execute("SELECT kind,name FROM chat_members WHERE id=?",(target,)).fetchone()
        if member is None or member["kind"]!="ai":raise PermissionError("AI required")
        previous=db.execute("SELECT * FROM chat_identity_changes WHERE target=?",(target,)).fetchone()
        if previous:
            if (previous["old_name"],previous["new_name"],member["name"])!=(expected_name,new_name,new_name):
                raise Conflict("identity cutover differs")
            return {"event_boundary":previous["event_boundary"],"changed":False}
        if member["name"]!=expected_name:raise Conflict("unexpected prior name")
        tail=db.execute("SELECT coalesce(max(seq),0) FROM events").fetchone()[0]
        cursor=db.execute("SELECT cursor FROM event_consumers WHERE name='chat-worker-v1'").fetchone()
        if cursor is None or cursor[0]!=tail or db.execute("SELECT 1 FROM event_deliveries WHERE status!='done'").fetchone():
            raise Conflict("chat queue not drained")
        for row in db.execute("SELECT room FROM chat_memberships WHERE member=?",(target,)).fetchall():
            room=row[0]
            boundary=db.execute("SELECT coalesce(max(seq),0) FROM chat_messages WHERE room=?",(room,)).fetchone()[0]
            db.execute("INSERT INTO chat_identity_boundaries VALUES(?,?,?)",(room,target,boundary))
        db.execute("UPDATE chat_members SET name=? WHERE id=?",(new_name,target))
        db.execute("INSERT INTO chat_identity_changes VALUES(?,?,?,?)",(target,expected_name,new_name,tail))
        return {"event_boundary":tail,"changed":True}

def reply_body(body,name):
    """The chat UI supplies the speaker label; remove exact redundant self-labels only."""
    original=body.strip()
    result=original
    for _ in range(8):
        prefix=next((p for p in (name+":",name+"：") if result.startswith(p)),None)
        if prefix is None:break
        result=result[len(prefix):].lstrip()
    return result or original

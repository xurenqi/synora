"""Singleton server policy namespace. Never changes the authenticated actor."""
from synora.store import Conflict

def init(store):
    with store.transaction() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS rebuild_shared_policy(
            singleton INTEGER PRIMARY KEY CHECK(singleton=1), owner TEXT NOT NULL)""")

def configured(db):
    row=db.execute("SELECT owner FROM rebuild_shared_policy WHERE singleton=1").fetchone()
    return row["owner"] if row else None

def owner(db,actor):
    return configured(db) or actor

def bind(db,policy_owner):
    """Explicit operator migration only; never infer authority from a request."""
    if not isinstance(policy_owner,str) or not policy_owner:
        raise ValueError("invalid policy owner")
    current=configured(db)
    if current is not None and current!=policy_owner:
        raise Conflict("shared policy already bound")
    db.execute("INSERT OR IGNORE INTO rebuild_shared_policy VALUES(1,?)",(policy_owner,))

"""Opt-in per-account MA mode; host availability is operator controlled."""
from . import ma_persistent, ma_advisor
import shutil

MODES=("off","shadow","consume")

def available(chat):
    return (chat.ma_available and chat.independent_environment and
            shutil.which("node") is not None and ma_persistent.WORKER.is_file()
            and ma_advisor.WORKER.is_file())

def read(db,owner):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE name='rebuild_ma_settings'").fetchone():
        return {"mode":"off","archive":False}
    row=db.execute("SELECT mode,archive FROM rebuild_ma_settings WHERE owner=?",(owner,)).fetchone()
    return {"mode":row[0],"archive":bool(row[1])} if row else {"mode":"off","archive":False}

def view(chat,owner):
    with chat.store.transaction(write=False) as db:
        config=read(db,owner)
    return {**config,"available":available(chat)}

def save(chat,owner,body):
    if not available(chat):raise PermissionError("MA unavailable")
    if not isinstance(body,dict) or set(body)!={"mode","archive"} or body["mode"] not in MODES or type(body["archive"]) is not bool:
        raise ValueError("invalid MA settings")
    with chat.store.transaction() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS rebuild_ma_settings(
            owner TEXT PRIMARY KEY,mode TEXT NOT NULL CHECK(mode IN ('off','shadow','consume')),
            archive INTEGER NOT NULL CHECK(archive IN (0,1)))""")
        db.execute("""INSERT INTO rebuild_ma_settings VALUES(?,?,?)
            ON CONFLICT(owner) DO UPDATE SET mode=excluded.mode,archive=excluded.archive""",
            (owner,body["mode"],int(body["archive"] and body["mode"]!="off")))
    return view(chat,owner)

def flags(chat,owner,*,guest=False):
    # Direct constructor switches remain for independent tests, not host settings.
    if not chat.ma_available:
        return chat.ma_shadow,chat.ma_consume,chat.ma_persist,chat.ma_archive
    if not available(chat):return False,False,False,False
    # Only the authenticated WSGI role supplies guest; never a client flag.
    # Keep the existing operator gate and avoid enabling the optional archive.
    if guest is True:return True,True,True,False
    with chat.store.transaction(write=False) as db:row=read(db,owner)
    active=row["mode"]!="off"
    return active,row["mode"]=="consume",active,active and row["archive"]

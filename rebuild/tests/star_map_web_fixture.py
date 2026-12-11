"""Local synthetic WSGI fixture, never start this harness in production."""
import time
from contextlib import contextmanager
from types import SimpleNamespace
from wsgiref.simple_server import make_server
import test_ma_star_map as fixture
from rebuild.chat import make_app

fixture.NOW=time.time()
test=fixture.StarMapTests()
test.setUp()
db=test.db
from rebuild import ma_advisor, ma_history_sync, ma_persistent
from rebuild.ma_runtime import relation_candidates as rc
# Independent same-owner conversation, with no shared words or transitions.
db.execute("INSERT INTO rebuild_sessions VALUES(?,?)",("c"*32,"owner-a"))
db.executemany("INSERT INTO rebuild_turns VALUES(?,?,?,?,?,?,?)",[
    ("1"*32,"c"*32,"灯塔 海鸥","",fixture.NOW-2,98,"done"),
    ("2"*32,"c"*32,"钢琴 小提琴","",fixture.NOW-1,99,"done")])
for ref,session,body,offset in [('a3','a','我喜欢橘子',4),('a4','a','橘子属于水果',3),('b2','b','我拥有钢琴',2)]:
    db.execute('INSERT INTO rebuild_turns VALUES(?,?,?,?,?,?,?)',(ref,session,body,'知道了',fixture.NOW-offset,10+offset,'done'))
for owner in ('owner-a','owner-b'):
    events=ma_advisor.history(db,owner,'',before=fixture.NOW)
    rc.sync(db,owner,events)
    state=ma_persistent.invoke('sync',None,events=ma_history_sync.safe_events(events))['state']
    body=ma_persistent.encode(state)
    db.execute('UPDATE rebuild_ma_index SET snapshot=?,sha256=? WHERE owner=?',(body,ma_persistent.digest(body),owner))
@contextmanager
def transaction(write=True):
    assert not write
    yield db
def principal(env):
    # Test-only authentication, loopback server, synthetic database.
    return {"a":("owner-a",True),"b":("owner-b",True),"guest":("owner-a",False)}.get(env.get("HTTP_X_FIXTURE_IDENTITY"))
chat=SimpleNamespace(store=SimpleNamespace(transaction=transaction))
app=make_app(chat,lambda env:None,"http://127.0.0.1:18769",verified_principal=principal)
# B's graph is intentionally stale.
db.execute("UPDATE rebuild_turns SET prompt='changed' WHERE id='b1'")
db.commit()
with make_server("127.0.0.1",18769,app) as server:
    print("READY",flush=True)
    server.serve_forever()

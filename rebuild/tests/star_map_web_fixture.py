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

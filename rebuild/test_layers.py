import io
import json
import tempfile
import unittest
import uuid

from rebuild.chat import Chat, make_app
from synora.runtime import Reply
from synora.store import Conflict


class Capture:
    name, model = "mock", "test"
    def __init__(self):
        self.requests = []
    async def complete(self, messages):
        self.requests.append(messages)
        return Reply("reply", {})


class LayerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = tmp.name
        self.model = Capture()
        self.chat = Chat(self.directory, [self.model])

    def test_shared_across_sessions_and_provider_calls(self):
        for layer, body in [("L0", "rules"), ("L1", "identity"), ("L2", "notes")]:
            self.chat.layers.write("owner", layer, body, 0)
        one = self.chat.create("owner")
        self.chat.send("owner", one, uuid.uuid4().hex, "mock", "first")
        self.chat.send("owner", one, uuid.uuid4().hex, "mock", "second")
        self.assertEqual([m["role"] for m in self.model.requests[-1]],
                         ["system", "system", "user", "user", "assistant", "user"])
        other = Chat(self.directory, [self.model])
        two = other.create("owner")
        other.send("owner", two, uuid.uuid4().hex, "mock", "new session")
        self.assertEqual(self.model.requests[-1][:3], self.model.requests[0][:3])
        self.assertEqual(len(self.model.requests[-1]), 4)
        self.assertEqual(len(self.model.requests), 3)

    def test_revisions_and_owner_scope(self):
        result = self.chat.layers.write("owner", "L2", "one", 0)
        self.assertEqual(result["revision"], 1)
        other = Chat(self.directory, [])
        with self.assertRaises(Conflict):
            other.layers.write("owner", "L2", "stale", 0)
        self.assertEqual(other.layers.read("other")["L2"]["body"], "")
        self.assertEqual(other.layers.write("owner", "L2", "one", 1), result)
        other.layers.write("owner", "L2", "", 1)
        self.assertEqual(self.chat.layers.read("owner")["L2"]["revision"], 2)
        with self.assertRaises(ValueError):
            other.layers.write("owner", "L3", "history", 0)
        with self.assertRaises(ValueError):
            other.layers.write("owner", "L0", "x" * 4001, 0)

    def test_http_boundary(self):
        app = make_app(self.chat, lambda env: env.get("identity"), "https://example.test")
        def call(owner=None, body=None, origin=None):
            raw = json.dumps(body).encode() if body is not None else b""
            env = {"PATH_INFO": "/api/layers", "REQUEST_METHOD": "POST" if body is not None else "GET",
                   "CONTENT_LENGTH": str(len(raw)), "CONTENT_TYPE": "application/json",
                   "wsgi.input": io.BytesIO(raw), "identity": owner, "HTTP_ORIGIN": origin}
            status = []
            data = b"".join(app(env, lambda s, h: status.append(s)))
            return status[0], json.loads(data)
        self.assertTrue(call()[0].startswith("401"))
        body = {"layer": "L0", "body": "test", "revision": 0, "owner": "other"}
        self.assertTrue(call("owner", body)[0].startswith("403"))
        self.assertTrue(call("owner", body, "https://example.test")[0].startswith("200"))
        self.assertTrue(call("owner", body, "https://example.test")[0].startswith("409"))
        self.assertEqual(call("owner")[1]["L0"]["body"], "test")
        self.assertEqual(call("other")[1]["L0"]["body"], "")


if __name__ == "__main__":
    unittest.main()

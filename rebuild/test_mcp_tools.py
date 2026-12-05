import io
import json
import tempfile
import unittest
import uuid

from rebuild.chat import Chat, make_app
from rebuild.mcp_tools import ChatTools
from synora.runtime import Reply


class Model:
    name = "DeepSeek"
    model = "test"

    def __init__(self):
        self.calls = 0

    async def complete(self, messages):
        self.calls += 1
        return Reply("test response", {})


class MCPAdapterTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.model = Model()
        self.chat = Chat(tmp.name, [self.model])
        self.app = make_app(self.chat, lambda env: env.get("verified_test_owner"),
                            "https://example.test")

    def tools(self, owner):
        def request(method, path, body):
            data = json.dumps(body).encode() if body is not None else b""
            env = {"PATH_INFO": path, "REQUEST_METHOD": method,
                   "CONTENT_LENGTH": str(len(data)), "CONTENT_TYPE": "application/json",
                   "HTTP_ORIGIN": "https://example.test", "wsgi.input": io.BytesIO(data),
                   "verified_test_owner": owner}
            status = []
            raw = b"".join(self.app(env, lambda s, h: status.append(s)))
            if not status[0].startswith("2"):
                raise PermissionError("application rejected request")
            return json.loads(raw)
        return ChatTools(request)

    def test_chat_feedback_and_owner_isolation(self):
        tools = self.tools("owner")
        sid = tools.create()["id"]
        self.assertEqual(tools.sessions()["providers"], ["DeepSeek"])
        rid = uuid.uuid4().hex
        self.assertEqual(tools.send(sid, rid, "DeepSeek", "hello")["state"], "done")
        self.assertEqual(tools.send(sid, rid, "DeepSeek", "hello")["answer"], "test response")
        self.assertEqual(self.model.calls, 1)
        self.assertEqual(tools.history(sid)[0]["id"], rid)
        self.assertEqual(tools.reflect(sid, rid, "DeepSeek")["state"], "done")
        self.assertEqual(tools.feedback()["note"]["turn"], rid)
        self.assertEqual(self.model.calls, 2)
        with self.assertRaises(PermissionError):
            self.tools("other").history(sid)
        with self.assertRaises(PermissionError):
            self.tools(None).sessions()
        self.assertIsNone(self.tools("other").feedback()["note"])

    def test_invalid_route_parameters_never_reach_transport(self):
        def forbidden(*args):
            self.fail("unexpected request")
        tools = ChatTools(forbidden)
        with self.assertRaises(ValueError):
            tools.history("../../settings")
        with self.assertRaises(ValueError):
            tools.send("a" * 32, "b" * 32, "other", "hello")
        with self.assertRaises(ValueError):
            tools.reflect("a" * 32, "../send", "Qwen")

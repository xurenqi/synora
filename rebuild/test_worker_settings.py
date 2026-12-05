import io
import json
import tempfile
import unittest

from rebuild.chat import Chat, make_app
from rebuild.model_config import ModelConfig
from rebuild.host import qwen_endpoint


class WorkerSettingsTest(unittest.TestCase):
    def test_independent_instances_see_saved_models_and_preserve_keys(self):
        with tempfile.TemporaryDirectory() as root:
            a = ModelConfig(root, [], qwen_endpoint)
            b = ModelConfig(root, [], qwen_endpoint)
            ca = Chat(root, a.providers())
            cb = Chat(root, b.providers())
            origin = "https://example.test"
            app = make_app(cb, lambda env: "owner", origin, b)
            a.update({"provider": "DeepSeek", "enabled": True, "model": "test-a", "key": "synthetic-a"}, ca)
            self.assertTrue(b.view()["DeepSeek"]["configured"])
            b.update({"provider": "Qwen", "enabled": True, "model": "test-b", "key": "synthetic-b",
                      "endpoint": "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"}, cb)
            a.update({"provider": "DeepSeek", "enabled": True, "model": "test-c", "key": ""}, ca)
            self.assertEqual(b.view()["DeepSeek"]["model"], "test-c")
            self.assertTrue(b.view()["Qwen"]["configured"])
            codes = []
            result = b"".join(app({"PATH_INFO": "/api/sessions", "REQUEST_METHOD": "GET",
                                  "wsgi.input": io.BytesIO()}, lambda status, headers: codes.append(status)))
            self.assertEqual(codes, ["200 OK"])
            self.assertEqual(set(json.loads(result)["providers"]), {"DeepSeek", "Qwen"})


if __name__ == "__main__":
    unittest.main()

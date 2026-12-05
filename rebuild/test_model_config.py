import tempfile
import unittest
from pathlib import Path
from rebuild.chat import Chat
from rebuild.host import qwen_endpoint
from rebuild.model_config import ModelConfig

class ModelConfigTests(unittest.TestCase):
    def test_private_write_only_settings(self):
        with tempfile.TemporaryDirectory() as d:
            settings=ModelConfig(d,[],qwen_endpoint)
            chat=Chat(d,[])
            result=settings.update({"provider":"DeepSeek","enabled":True,"model":"fixture","key":"fake-secret"},chat)
            self.assertTrue(result["DeepSeek"]["configured"])
            self.assertNotIn("fake-secret",repr(result))
            self.assertEqual(Path(d,"model-settings.json").stat().st_mode&0o777,0o600)
            reloaded=ModelConfig(d,[],qwen_endpoint)
            self.assertEqual(reloaded.providers()[0].model,"fixture")
            reloaded.update({"provider":"DeepSeek","enabled":True,"model":"fixture2","key":""},chat)
            self.assertEqual(chat.runtime.providers["DeepSeek"].model,"fixture2")
            reloaded.update({"provider":"DeepSeek","enabled":False},chat)
            self.assertNotIn("DeepSeek",chat.runtime.providers)
            self.assertNotIn("fake-secret",Path(d,"model-settings.json").read_text())
    def test_reject_foreign_endpoint(self):
        with tempfile.TemporaryDirectory() as d:
            settings=ModelConfig(d,[],qwen_endpoint)
            with self.assertRaises(ValueError):
                settings.update({"provider":"Qwen","enabled":True,"model":"fixture","endpoint":"https://other.test/","key":"fake-secret"},Chat(d,[]))
            self.assertFalse(Path(d,"model-settings.json").exists())

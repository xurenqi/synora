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


    def test_deepseek_thinking_setting_persists_and_preserves_default_provider(self):
        from synora.runtime import CompatibleProvider
        with tempfile.TemporaryDirectory() as d:
            original=CompatibleProvider("DeepSeek","https://api.deepseek.com/chat/completions","fixture","FIXTURE_ONLY",max_tokens=2048,thinking="disabled")
            settings=ModelConfig(d,[original],qwen_endpoint)
            chat=Chat(d,[original])
            body={"provider":"DeepSeek","enabled":True,"model":"fixture","key":""}
            self.assertEqual(settings.view()["DeepSeek"]["thinking"],"disabled")
            enabled=settings.update({**body,"thinking":"enabled"},chat)
            self.assertEqual(enabled["DeepSeek"]["thinking"],"enabled")
            self.assertEqual(original.thinking,"disabled")
            active=chat.runtime.providers["DeepSeek"]
            self.assertEqual(active._payload([])["thinking"],{"type":"enabled"})
            self.assertEqual(active.max_tokens,4096)
            self.assertEqual(ModelConfig(d,[original],qwen_endpoint).providers()[0].thinking,"enabled")
            with self.assertRaises(ValueError):
                settings.update({**body,"thinking":"invalid"},chat)
            self.assertEqual(settings.view()["DeepSeek"]["thinking"],"enabled")
            settings.update({**body,"thinking":"disabled"},chat)
            self.assertEqual(chat.runtime.providers["DeepSeek"]._payload([])["thinking"],{"type":"disabled"})
            self.assertEqual(chat.runtime.providers["DeepSeek"].max_tokens,2048)

    def test_existing_private_model_defaults_and_toggles(self):
        with tempfile.TemporaryDirectory() as d:
            settings=ModelConfig(d,[],qwen_endpoint)
            chat=Chat(d,[])
            body={"provider":"DeepSeek","enabled":True,"model":"fixture","key":"fixture-only"}
            settings.update(body,chat)
            self.assertEqual(chat.runtime.providers["DeepSeek"].thinking,"disabled")
            settings.update({**body,"key":"","thinking":"enabled"},chat)
            self.assertEqual(chat.runtime.providers["DeepSeek"].thinking,"enabled")
            settings.update({**body,"key":""},chat)
            self.assertEqual(chat.runtime.providers["DeepSeek"].thinking,"enabled")

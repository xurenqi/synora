import os,tempfile,unittest,uuid
from unittest.mock import patch
from rebuild.chat import Chat
from rebuild import ace
from rebuild.model_config import KeyProvider
from synora.runtime import Reply

class ChatThinkingTests(unittest.TestCase):
    def test_per_turn_mode_isolated_and_retry_identity(self):
        from synora.store import Conflict
        with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{"SYNORA_DIALOGUE_TYPES":"off"}):
            ds=KeyProvider("DeepSeek","https://api.deepseek.com/chat/completions","fixture","fixture-only","enabled")
            chat=Chat(root,[ds],independent_environment=True)
            seen=[]
            def response(provider,*args):
                seen.append((provider.thinking,provider.max_tokens))
                return Reply("fixture reply",{})
            with patch.object(KeyProvider,"_complete",response),patch.object(KeyProvider,"_complete_stream",response):
                for owner,guest,mode in [("owner",False,"disabled"),("friend",True,"enabled"),("owner",False,"enabled"),("friend",True,"disabled")]:
                    sid=chat.create(owner);turn=uuid.uuid4().hex
                    ace.save_settings(chat.store,owner,"manual","A",False)
                    self.assertEqual(chat.send(owner,sid,turn,"DeepSeek","hello",guest=guest,thinking=mode)["state"],"done")
                    self.assertEqual(seen[-1],(mode,4096 if mode=="enabled" else 2048))
                    self.assertIs(chat.runtime.providers["DeepSeek"],ds)
                    self.assertEqual(ds.thinking,"enabled")
                    self.assertEqual(chat.send(owner,sid,turn,"DeepSeek","hello",guest=guest,thinking=mode)["state"],"done")
                    with self.assertRaises(Conflict):
                        chat.send(owner,sid,turn,"DeepSeek","hello",guest=guest,thinking="disabled" if mode=="enabled" else "enabled")
                self.assertEqual(len(seen),4)
                with self.assertRaises(ValueError):
                    chat.send("owner",sid,uuid.uuid4().hex,"DeepSeek","hello",thinking="bad")

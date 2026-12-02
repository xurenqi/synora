import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from synora.model_setup import ModelSetup, ENDPOINT, MODEL
from synora.chat_web import make_handler

class ModelSetupTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.owner="a"*32
        self.setup=ModelSetup(self.root,self.owner)

    async def test_private_file_and_explicit_network(self):
        with self.assertRaises(PermissionError):
            self.setup.deepseek(allow_network=True)
        self.setup.save("sk-synthetic-fixture-000001")
        self.assertTrue(self.setup.status()["configured"])
        with self.assertRaises(PermissionError):
            self.setup.deepseek()
        with self.assertRaises(ValueError):
            make_handler(None,0,model_setup=self.setup)
        self.assertEqual((self.root/"deepseek.key").stat().st_mode&0o777,0o600)
        (self.root/"deepseek.key").chmod(0o644)
        with self.assertRaises(PermissionError):
            self.setup.status()

    async def test_fixed_endpoint_and_completed_reply(self):
        self.setup.save("sk-synthetic-fixture-000001")
        request_list=[]
        class Response:
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def read(self,n):
                return json.dumps({"choices":[{"finish_reason":"stop","message":{"content":"{\"no_change\":true}"}}],"usage":{"prompt_tokens":15,"completion_tokens":8}}).encode()
        class Opener:
            def open(self,req,timeout):
                request_list.append((req,timeout))
                return Response()
        with patch("synora.model_setup.build_opener",return_value=Opener()):
            reply=await self.setup.deepseek(allow_network=True).complete([{"role":"user","content":"synthetic json"}])
        req,timeout=request_list[0]
        self.assertEqual(req.full_url,ENDPOINT)
        self.assertEqual(timeout,30)
        body=json.loads(req.data)
        self.assertEqual(body["model"],MODEL)
        self.assertEqual(body["thinking"],{"type":"disabled"})
        self.assertEqual(body["max_tokens"],256)
        self.assertEqual(body["response_format"],{"type":"json_object"})
        self.assertFalse(body["stream"])
        self.assertEqual(reply.usage["prompt_tokens"],15)
        self.assertEqual(reply.text,'{"no_change":true}')

    async def test_symlink_and_invalid_replacement(self):
        with self.assertRaises(FileNotFoundError):
            self.setup.save("sk-synthetic-fixture-000001",replace=True)
        target=self.root/"unrelated"
        target.write_text("test")
        (self.root/"deepseek.key").symlink_to(target)
        with self.assertRaises(PermissionError):
            self.setup.save("sk-synthetic-fixture-000001",replace=True)
        self.assertEqual(target.read_text(),"test")

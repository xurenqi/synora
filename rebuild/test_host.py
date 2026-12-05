import time
import unittest
from types import SimpleNamespace
import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from rebuild.host import AccessAuth, configured_providers, qwen_endpoint

class HostTests(unittest.TestCase):
    def test_signed_identity(self):
        private=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        issuer="https://test-team.cloudflareaccess.com"
        audience="a"*64
        keys=SimpleNamespace(get_signing_key_from_jwt=lambda token: SimpleNamespace(key=private.public_key()))
        auth=AccessAuth(issuer,audience,"owner@example.test",key_client=keys)
        base={"iss":issuer,"aud":[audience],"sub":"owner-subject","email":"owner@example.test",
              "type":"app","iat":int(time.time()),"exp":int(time.time())+120}
        def verify(changes):
            token=jwt.encode({**base,**changes},private,algorithm="RS256",headers={"kid":"test"})
            return auth({"HTTP_CF_ACCESS_JWT_ASSERTION":token})
        self.assertEqual(verify({}),"owner-subject")
        self.assertIsNone(verify({"email":"other@example.test"}))
        self.assertIsNone(verify({"aud":["b"*64]}))
        self.assertIsNone(verify({"exp":int(time.time())-1}))
        self.assertIsNone(auth({"HTTP_CF_ACCESS_AUTHENTICATED_USER_EMAIL":"owner@example.test"}))

    def test_explicit_model_configuration(self):
        self.assertEqual(configured_providers({}),[])
        endpoint="https://workspace.cn-beijing.maas.aliyuncs.com/compatible-mode/v1/chat/completions"
        providers=configured_providers({"DEEPSEEK_API_KEY":"fixture","SYNORA_DEEPSEEK_MODEL":"fixture",
            "DASHSCOPE_API_KEY":"fixture","SYNORA_QWEN_MODEL":"fixture","SYNORA_QWEN_ENDPOINT":endpoint})
        self.assertEqual([p.name for p in providers],["DeepSeek","Qwen"])
        self.assertEqual(providers[1].endpoint,endpoint)
        for bad in ("http://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
            "https://dashscope.aliyuncs.com.evil.test/compatible-mode/v1/chat/completions",
            "https://user@dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"):
            with self.assertRaises(ValueError):
                qwen_endpoint(bad)

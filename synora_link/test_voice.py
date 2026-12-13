"""Synthetic identities only. No live model or mailbox calls."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
import jwt
from starlette.testclient import TestClient
from synora_link import test_mcp_host as base, voice
from synora_link.mcp_host import ORIGIN, build_http_app


class VoiceTests(unittest.TestCase):
    def setUp(self):
        self.h = h = base.MCPTests()
        self.addCleanup(h.doCleanups)
        h.setUp()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.enterContext(patch.object(voice, "ROOT", self.root))
        self.client = self.enterContext(TestClient(
            build_http_app(h.mail, h.creds, h.gate, voice=True), base_url=ORIGIN))
        self.job = "f"*40
        self.headers = h.headers()
        self.key = voice.file_id(self.headers["Cf-Access-Jwt-Assertion"], self.job)
        self.url = "/mcp?voice=" + self.job
        self.path = self.root / (self.key + ".wav")

    def test_playback(self):
        self.path.write_bytes(b"RIFFsynthetic")
        self.assertEqual(self.client.get(self.url).status_code, 401)
        other = jwt.decode(self.headers["Cf-Access-Jwt-Assertion"], options={"verify_signature":False})
        other["email"] = "different@example.invalid"
        other["sub"] = "different"
        token = jwt.encode(other, self.h.key, algorithm="RS256", headers={"kid":"test"})
        self.assertEqual(self.client.get(self.url, headers={"cf-access-jwt-assertion":token}).status_code, 404)
        page = self.client.get(self.url, headers=self.headers)
        self.assertIn("<audio", page.text)
        self.assertIn("no-store", page.headers["cache-control"])
        clip = self.client.get(self.url + "&audio=1", headers={**self.headers,"Range":"bytes=0-3"})
        self.assertEqual((clip.status_code, clip.content), (206,b"RIFF"))
        self.h.creds.revoke("mio")
        self.assertEqual(self.client.get(self.url, headers=self.headers).status_code,403)

    def test_expiry(self):
        self.path.write_bytes(b"audio")
        os.utime(self.path,(time.time()-920,)*2)
        for url in [self.url, self.url+"&audio=1", "/mcp?voice=../reference.ogg"]:
            self.assertEqual(self.client.get(url,headers=self.headers).status_code,404)

    def test_registry_and_limits(self):
        items = self.h.rpc(self.client, "tools/list").json()["result"]["tools"]
        self.assertEqual({x["name"] for x in items},
                         {"link_send","link_read","link_status","voice_say","voice_status"})
        for line in ["", "x"*10, "啊"*61]:
            self.assertTrue(self.h.tool(self.client,"voice_say",{"text":line})["isError"])
        self.path.with_suffix(".wait").touch()
        result = self.h.output(self.h.tool(self.client, "voice_status", {"voice_id":self.job}))
        self.assertEqual(result["state"], "processing")
        self.assertIn("refresh", self.client.get(self.url,headers=self.headers).text)

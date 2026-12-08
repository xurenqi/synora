import asyncio
import json
import tempfile
import time
import unittest
from unittest.mock import patch
from rebuild import exa_public as exa,web_lookup as web

SEARCH="Title: Official news\nURL: https://example.org/news/123\nPublished: 2026-01-01T00:00:00.000Z\nAuthor: N/A\nHighlights:\nPublic evidence.\n\n---\n\nTitle: Another source\nURL: https://example.net/story/2\nPublished: N/A\nAuthor: N/A\nHighlights:\nOther evidence."
FETCH="# Official news\nURL: https://example.org/news/123\nPublished: 2026-01-01\n\nFull public article."

class Stub:
    calls=[]
    def __init__(self,deadline):pass
    def initialize(self):pass
    def call(self,name,args):
        self.calls.append((name,args))
        return [SEARCH] if name=="web_search_exa" else [FETCH]

class ExaTests(unittest.TestCase):
    def setUp(self):Stub.calls=[]
    def test_search_and_read(self):
        out=exa.search("public topic",time.monotonic()+8,web._item,web._url,web._text,read_article=True,session_factory=Stub)
        self.assertEqual(len(out),2)
        self.assertEqual(out[0]["published_or_updated"],"2026-01-01T00:00:00.000Z")
        self.assertEqual(out[0]["article_excerpt"],"Full public article.")
        self.assertNotIn("published_or_updated",out[1])
        self.assertEqual(Stub.calls[0][1]["query"],"public topic")
        self.assertEqual(Stub.calls[1],("web_fetch_exa",{"urls":["https://example.org/news/123"],"maxCharacters":1200}))
    def test_no_fetch_when_not_requested(self):
        exa.search("public topic",time.monotonic()+8,web._item,web._url,web._text,session_factory=Stub)
        self.assertEqual(len(Stub.calls),1)
    def test_reject_wrong_fetch_url_and_unapproved_paths(self):
        self.assertIsNone(exa.parse_fetch([FETCH],"https://example.net/different",web._text))
        for url in ("https://example.org/login","https://example.org/path?token=abc","https://example.org/","http://example.org/news","https://127.0.0.1/abc"):
            self.assertFalse(exa.fetch_target({"url":url},web._url))
    def test_explicit_configuration_and_result_budget(self):
        env={"SYNORA_WEB_ENABLED":"1","SYNORA_WEB_SOURCES":"auto,github"}
        desc,invoke=web.configured_tools(env)[web.TOOL]
        self.assertIn("source=github；",desc)
        self.assertEqual(asyncio.run(invoke({"source":"auto","query":"public topic"}))["status"],"not_configured")
        env["SYNORA_EXA_MCP_ENABLED"]="1"
        desc,invoke=web.configured_tools(env)[web.TOOL]
        self.assertIn("source=auto/bilibili/github；",desc)
        with patch.object(exa,"search",return_value=exa.parse_search([SEARCH],web._item)) as lookup:
            r=asyncio.run(invoke({"source":"auto","query":"public topic","read_article":True}))
            self.assertEqual(r["source"],"exa")
            self.assertEqual(r["status"],"selected")
            self.assertLessEqual(len(json.dumps(r,ensure_ascii=False)),web.MAX_EVIDENCE)
            self.assertTrue(lookup.call_args.kwargs["read_article"])
            self.assertEqual(asyncio.run(invoke({"source":"auto","query":"private@example.com"}))["status"],"not_configured")
            lookup.assert_called_once()
    def test_fetch_failure_keeps_search(self):
        class FailedFetch(Stub):
            def call(self,name,args):
                if name=="web_fetch_exa":raise RuntimeError("unavailable")
                return [SEARCH]
        r=exa.search("public topic",time.monotonic()+8,web._item,web._url,web._text,read_article=True,session_factory=FailedFetch)
        self.assertEqual(len(r),2)
        self.assertNotIn("article_excerpt",r[0])

if __name__=="__main__":
    unittest.main()

import json
import tempfile
import unittest
from unittest.mock import patch
from rebuild import direct_web as d, cognition, ace, web_lookup as web
from rebuild.chat import Chat
from rebuild.test_ace_dispatch import Recorder,tid

URL="https://example.org/page"
class DirectWebTests(unittest.TestCase):
    def test_constraints(self):
        self.assertEqual(d.clean({"url":URL}),URL)
        for url in ["https://127.0.0.1/","https://example.org/account","https://example.org/page?secret=a","https://example.org/%2e%2e","https://example.org/a/../b","https://a@example.org/page"]:
            self.assertIsNone(d.clean({"url":url}))
        self.assertIsNone(d.clean({"url":URL,"action":"click"}))
    def test_static_robots(self):
        from rebuild.search_convergence import Gate
        for permit in (True,False):
            with tempfile.TemporaryDirectory() as tmp:
                calls=[]
                def https(url,*args):
                    calls.append(url)
                    if url.endswith("/robots.txt"):return (b"User-agent: *\nDisallow: /private\n" if permit else b"User-agent: *\nDisallow: /\n"),"text/plain"
                    return b"<main><p>"+b"Fixture public information. "*10+b"</p></main>","text/html"
                r=d._read({"url":URL},Gate(tmp),browser=False,https=https)
                self.assertEqual(r["status"],"selected" if permit else "unavailable")
                self.assertEqual(len(calls),2 if permit else 1)
    def test_preflight_and_consent(self):
        selection={"allow":True,"tool":d.BROWSER,"args":{"url":URL}}
        p=cognition.preflight_packet({"tool_lookup":selection})
        self.assertEqual(p["tool_lookup"]["tool"],d.BROWSER)
        p=cognition.preflight_packet({"tool_lookup":selection,"web_lookup":{"allow":True,"query":"test"}})
        self.assertTrue(p["lookup_unavailable"])
        self.assertNotIn("tool_lookup",p)
        for consent in (True,False):
            with tempfile.TemporaryDirectory() as tmp:
                calls=[];log=[]
                async def browse(args):
                    calls.append(args)
                    return {"source":d.BROWSER,"status":"selected","results":[{"url":URL,"article_excerpt":"unique fixture evidence"}]}
                async def search(args):
                    raise AssertionError("search should not be required")
                ds=Recorder("DeepSeek",["ok"],log)
                q=Recorder("Qwen",[json.dumps({"tool_lookup":selection})],log)
                chat=Chat(tmp,[ds,q],independent_environment=True,cognitive_tools={web.TOOL:("search",search),d.BROWSER:("browser",browse)})
                owner="a";session=chat.create(owner)
                ace.save_settings(chat.store,owner,"manual","B",False)
                r=chat.send(owner,session,tid(),"DeepSeek","Read a public page",web_allowed=consent)
                self.assertEqual(r["state"],"done")
                self.assertEqual(log,["Qwen","DeepSeek"])
                self.assertEqual(len(calls),int(consent))
                self.assertEqual("unique fixture evidence" in str(ds.requests),consent)
    def test_enabled_tools(self):
        with tempfile.TemporaryDirectory() as tmp:
            env={"SYNORA_WEB_ENABLED":"1","SYNORA_DATA_DIR":tmp,"SYNORA_DIRECT_FETCH_ENABLED":"1","SYNORA_BROWSER_ENABLED":"1"}
            with patch.object(d.Path,"is_socket",return_value=True):
                self.assertTrue(d.NAMES.issubset(web.configured_tools(env)))
            with patch.object(d.Path,"is_socket",return_value=False):
                self.assertNotIn(d.BROWSER,web.configured_tools(env))
            self.assertEqual(web.configured_tools({**env,"SYNORA_WEB_ENABLED":"0"}),{})

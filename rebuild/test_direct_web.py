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

    def test_failure_stage_and_cooldown(self):
        from rebuild.search_convergence import Gate
        with tempfile.TemporaryDirectory() as tmp:
            gate=Gate(tmp)
            def fetch(url,*args):
                if url.endswith("/robots.txt"):
                    return b"User-agent: *\nDisallow: /private\n","text/plain"
                raise TimeoutError("fixture")
            r=d._read({"url":URL},gate,browser=True,https=fetch)
            self.assertEqual((r["stage"],r["reason"]),("document","timeout"))
            self.assertGreaterEqual(r["elapsed_ms"],0)
            self.assertEqual(d._read({"url":URL},gate,browser=True,https=fetch)["reason"],"cooldown")

    def test_connection_fallback_before_http(self):
        import time
        calls=[]
        marker=object()
        def tcp(addr,timeout,source_address):
            calls.append(addr)
            if len(calls)==1:raise TimeoutError("fixture")
            return marker
        def response(conn,*args,**kwargs):
            self.assertIs(conn._create_connection(("example.org",443),3),marker)
            return b"public","text/html"
        with patch.object(web,"_public_ips",return_value=["192.0.2.1","192.0.2.2"]),patch.object(web.socket,"create_connection",side_effect=tcp),patch.object(web,"_read_response",side_effect=response) as reader:
            self.assertEqual(web._https(URL,1000,time.monotonic()+5,"text/html"),(b"public","text/html"))
            self.assertEqual(calls,[("192.0.2.1",443),("192.0.2.2",443)])
            self.assertEqual(reader.call_count,1)
        with patch.object(web,"_public_ips",return_value=["192.0.2.1","192.0.2.2"]),patch.object(web,"_read_response",side_effect=web.PublicSourceError(403)) as reader:
            with self.assertRaises(web.PublicSourceError):web._https(URL,1000,time.monotonic()+5,"text/html")
            reader.assert_called_once()

    def test_failed_query_completion_projection(self):
        from rebuild import observe
        selection={"allow":True,"tool":d.BROWSER,"args":{"url":URL}}
        with tempfile.TemporaryDirectory() as tmp:
            log=[]
            async def browse(args):return {"status":"unavailable","stage":"document","reason":"timeout"}
            async def search(args):raise AssertionError("unrequested search")
            ds=Recorder("DeepSeek",["unavailable"],log)
            q=Recorder("Qwen",[json.dumps({"tool_lookup":selection})],log)
            chat=Chat(tmp,[ds,q],independent_environment=True,cognitive_tools={web.TOOL:("search",search),d.BROWSER:("browser",browse)})
            owner="a";session=chat.create(owner);turn=tid()
            ace.save_settings(chat.store,owner,"manual","B",False)
            r=chat.send(owner,session,turn,"DeepSeek","Read a public page",web_allowed=True)
            self.assertEqual(r["state"],"done")
            snap=observe.snapshot(chat,owner,session,turn)
            finished=[x for x in snap["stages"] if x["label"]=="查询结束"]
            self.assertEqual(len(finished),1)
            self.assertIn("网页获取：超时",finished[0]["detail"])
            self.assertEqual(finished[0]["status"],"unavailable")
            projected=observe.public_projection(snap)
            self.assertIn({"label":"浏览公开网页","status":"未取得资料"},projected["steps"])
            self.assertEqual(log,["Qwen","DeepSeek"])

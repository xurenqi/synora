import asyncio
import concurrent.futures
import json
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from rebuild import search_convergence as sc,web_lookup as web,exa_public as exa

ALLOW=b"User-agent: *\nDisallow: /private\n"
BODY=b"<html><title>Public article</title><main><h1>Title</h1><p>"+b"Public source evidence. "*10+b"</p></main><footer>irrelevant footer</footer></html>"

def item(i,host=None,title=None):
    return web._item(title or "Public topic "+str(i),"https://"+(host or "example"+str(i)+".org")+"/article/"+str(i),"Relevant public topic facts "+str(i))

class ConvergenceTests(unittest.TestCase):
    def test_rank_deduplicates_and_preserves_diversity(self):
        rows=[item(0,"example.org"),item(1,"example.org"),item(2),item(3)]
        rows.append(dict(rows[0],url=rows[0]["url"]+"?utm_source=test"))
        rows.extend(item(i) for i in range(5,12))
        chosen,n=sc.rank("public topic",rows,web._url)
        self.assertEqual(n,11)
        self.assertEqual(len(chosen),4)
        self.assertEqual(chosen[0]["url"],rows[0]["url"])
        self.assertGreaterEqual(len({web._url(x["url"]).hostname for x in chosen}),3)

    def test_promotion_filter_preserves_facts_and_sources(self):
        ad={"title":"【广告】限时折扣","url":"https://example.org/ad","excerpt":"立即购买。"}
        article={"title":"英伟达发布新产品及售价","url":"https://example.org/news","excerpt":"新品于12月发布。立即购买，享受优惠。售价299美元。","published_or_updated":"2026-12-01"}
        report={"title":"广告行业调查与赞助政策","url":"https://example.org/report","excerpt":"调查发现广告支出增加。"}
        english={"title":"New product launch","url":"https://example.org/english","excerpt":"The device costs $299. Buy now and save. It ships on Friday."}
        rows=[ad,article,report,english,dict(item(5),is_sponsored=True)]
        result,n=sc.rank("产品 发布",rows,web._url)
        self.assertEqual(n,3)
        out={x["url"]:x for x in result}
        self.assertEqual(out[article["url"]]["excerpt"],"新品于12月发布。 售价299美元。")
        self.assertEqual(out[article["url"]]["published_or_updated"],"2026-12-01")
        self.assertEqual(out[report["url"]]["excerpt"],report["excerpt"])
        self.assertEqual(out[english["url"]]["excerpt"],"The device costs $299. It ships on Friday.")
        self.assertEqual(article["excerpt"],"新品于12月发布。立即购买，享受优惠。售价299美元。")

    def test_public_search_ad_filter_before_result_cap(self):
        ads=[{"title":"Sponsored: sale","url":"https://example.org/ad"+str(i),"excerpt":"Buy now."} for i in range(4)]
        facts=[item(i) for i in range(4,8)]
        with patch.object(web,"_searxng",return_value=ads+facts):
            result=web.search({"query":"product","source":"auto"},port=8888)
        self.assertEqual(len(result["results"]),4)
        self.assertTrue(all(x["url"] in {f["url"] for f in facts} for x in result["results"]))
        with patch.object(web,"_searxng",return_value=ads):
            result=web.search({"query":"product","source":"auto"},port=8888)
        self.assertEqual(result["status"],"no_results")
        self.assertEqual(result["results"],[])

    def test_article_and_direct_read_ad_filter(self):
        from rebuild import direct_web
        body="The new device launches in December. "*4
        raw=("<main><p>"+body+"</p><p>Buy now and save!</p><p>It costs $299.</p></main>").encode()
        text=sc.extract(raw)
        self.assertIn("It costs $299.",text)
        self.assertNotIn("Buy now",text)
        result=direct_web._result("https://example.org/news",direct_web.BROWSER,"新品今日发布。立即购买。价格299元。")
        self.assertEqual(result["results"][0]["article_excerpt"],"新品今日发布。 价格299元。")
        self.assertEqual(direct_web._result("https://example.org/ad",direct_web.BROWSER,"立即购买。")["status"],"unavailable")

    def test_gate_cross_instance_cooldown(self):
        with tempfile.TemporaryDirectory() as d:
            a,b=sc.Gate(d),sc.Gate(d)
            self.assertTrue(a.reserve("example.org",10))
            self.assertFalse(b.reserve("example.org",1))
            self.assertTrue(b.reserve("example.net",1))
            a.pause("example.net",100)
            self.assertFalse(b.reserve("example.net",1))

    def test_robots_disallow_and_challenge(self):
        with tempfile.TemporaryDirectory() as d:
            gate=sc.Gate(d)
            requests=[]
            def denied(url,*args):
                requests.append(url)
                return b"User-agent: *\nDisallow: /\n","text/plain"
            r=item(1)
            self.assertIsNone(sc.read_page(r,time.monotonic()+5,gate,denied,web._url))
            self.assertEqual(requests,["https://example1.org/robots.txt"])
            self.assertFalse(gate.reserve("example1.org",1))
            self.assertFalse(sc.robots_allowed(b"User-agent: *\nDisallow: /a*\n",r["url"]))
            self.assertIsNone(sc.extract(b"<title>Verify you are human</title>"+BODY))
            self.assertEqual(sc.retry_seconds(web.PublicSourceError(429,"7200")),7200)

    def test_parallel_read_limit_and_budget(self):
        with tempfile.TemporaryDirectory() as d:
            called=[]
            def read(url,*args):
                called.append(url)
                return (ALLOW,"text/plain") if url.endswith("/robots.txt") else (BODY,"text/html")
            env={"SYNORA_WEB_ENABLED":"1","SYNORA_WEB_SOURCES":"auto,github",
                "SYNORA_EXA_MCP_ENABLED":"1","SYNORA_LOCAL_SEARCH_ENABLED":"1","SYNORA_DATA_DIR":d}
            _,invoke=web.configured_tools(env)[web.TOOL]
            with patch.object(exa,"search",return_value=[item(i) for i in range(12)]) as discover,patch.object(web,"_https",side_effect=read):
                result=asyncio.run(invoke({"query":"public topic","source":"auto","read_article":True}))
                self.assertEqual(result["unique_candidates"],12)
                self.assertEqual(result["source"],"exa")
                self.assertEqual(discover.call_args.kwargs["candidate_limit"],12)
                self.assertEqual(len(called),4)
                self.assertEqual(sum("article_excerpt" in x for x in result["results"]),2)
                self.assertLessEqual(len(json.dumps(result,ensure_ascii=False)),web.MAX_EVIDENCE)
                self.assertNotIn("irrelevant footer",str(result))
                self.assertEqual(asyncio.run(invoke({"query":"private@example.org","source":"auto"}))["status"],"not_configured")
                discover.assert_called_once()

    def test_inflight_coalescing_and_no_completed_cache(self):
        with tempfile.TemporaryDirectory() as d:
            entered=threading.Event();release=threading.Event();calls=[]
            gate=sc.Gate(d)
            def discover():
                calls.append(1);entered.set();release.wait(2);return [item(1)]
            def run():
                return sc.execute("public topic",False,time.monotonic()+5,gate,discover,None,web._url)
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                a=pool.submit(run)
                self.assertTrue(entered.wait(1))
                b=pool.submit(run)
                # Ensure the follower has entered before releasing the leader.
                time.sleep(.1)
                release.set()
                self.assertEqual(a.result(),b.result())
            self.assertEqual(len(calls),1)
            with self.assertRaisesRegex(RuntimeError,"cooldown"):run()
            self.assertEqual(len(calls),1)

if __name__=="__main__":
    unittest.main()

import asyncio
from datetime import date
import json
import tempfile
import time
import unittest
from unittest.mock import patch
from rebuild import search_convergence as sc,web_lookup as web,exa_public as exa

TODAY=date(2026,12,6)
def row(i,d=None):
    return web._item("B站热门新番 "+str(i),"https://example"+str(i)+".org/news/"+str(i),"动画播出资料 "+str(i),d)

class FreshnessTests(unittest.TestCase):
    def test_intent_and_dates(self):
        self.assertEqual(sc.infer_days("B站最近有什么热门新番"),30)
        self.assertEqual(sc.infer_days("今天有什么新闻"),1)
        self.assertEqual(sc.infer_days("本周游戏更新"),7)
        self.assertIsNone(sc.infer_days("2024年国创发布会历史回顾"))
        self.assertIsNone(sc.infer_days("动画制作原理"))
        self.assertEqual(sc.date_status(row(1,"2026-12-06"),TODAY,1),"recent")
        self.assertEqual(sc.date_status(row(1,"2026-12-05"),TODAY,1),"old")
        self.assertEqual(sc.date_status(row(1,"2026-12-07"),TODAY,30),"future")
        self.assertEqual(sc.date_status(row(1,"2026-02-30"),TODAY,30),"unknown")
    def test_old_high_rank_cannot_displace_recent(self):
        raw=[row(1,"2024-12-15"),row(2),row(3,"2026-12-05")]
        items,n=sc.rank("B站热门新番",raw,web._url,today=TODAY,days=30)
        self.assertEqual(n,3)
        self.assertEqual([x["url"] for x in items],[raw[2]["url"]])
        self.assertEqual(items[0]["source_date_status"],"recent")
        ordinary,_=sc.rank("B站热门新番",raw,web._url)
        self.assertEqual(ordinary[0]["url"],raw[0]["url"])
    def test_refinement_merges_and_returns_recent(self):
        with tempfile.TemporaryDirectory() as d:
            env={"SYNORA_WEB_ENABLED":"1","SYNORA_WEB_SOURCES":"auto","SYNORA_EXA_MCP_ENABLED":"1",
                 "SYNORA_LOCAL_SEARCH_ENABLED":"1","SYNORA_DATA_DIR":d}
            _,invoke=web.configured_tools(env)[web.TOOL]
            with patch.object(sc,"calendar_date",return_value=TODAY),patch.object(exa,"search",side_effect=[
                    [row(i,"2024-12-15") for i in range(12)],[row(12,"2026-12-05"),row(13)]] ) as discover:
                r=asyncio.run(invoke({"source":"auto","query":"B站最近有什么热门新番","recency_days":30}))
                self.assertEqual(r["unique_candidates"],14)
                self.assertEqual(r["freshness_status"],"recent_source_dates")
                self.assertEqual(r["search_attempts"],2)
                self.assertEqual(r["as_of"],"2026-12-06")
                self.assertEqual(len(r["results"]),1)
                self.assertIn("2026-12",discover.call_args_list[0].args[0])
                self.assertIn("after:2026-11-07",discover.call_args_list[1].args[0])
                self.assertIn("actual event",discover.call_args_list[1].kwargs["objective"])
                self.assertLessEqual(len(json.dumps(r,ensure_ascii=False)),web.MAX_EVIDENCE)
    def test_unverified_no_second_when_budget_short(self):
        with tempfile.TemporaryDirectory() as d:
            def unexpected():raise AssertionError("must not refine")
            r,n,m=sc.execute("recent news",False,time.monotonic()+2,sc.Gate(d),
                lambda:[row(1,"2024-12-15"),row(2)],None,web._url,
                days=30,today=TODAY,discover_recent=unexpected)
            self.assertEqual(m["freshness_status"],"unverified")
            self.assertEqual(m["search_attempts"],1)
            self.assertTrue(all(x["source_date_status"] in ("old","unknown") for x in r))
    def test_invalid_recency_and_non_auto(self):
        for value in (True,0,2,999,"30"):
            self.assertIsNone(web.clean_query({"query":"news","source":"auto","recency_days":value}))
        self.assertIsNone(web.clean_query({"query":"上海","source":"weather","recency_days":30}))
        self.assertEqual(web.clean_query({"query":"news","source":"auto","recency_days":30})["recency_days"],30)

if __name__=="__main__":unittest.main()

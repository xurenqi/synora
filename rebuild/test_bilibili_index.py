import asyncio
import unittest
from unittest.mock import patch
from rebuild import web_lookup as web, cognition

BV="BV1cbCTzUEVC"
URL="https://www.bilibili.com/video/"+BV+"/"

class BilibiliIndexTests(unittest.TestCase):
    def test_query_and_preflight(self):
        args={"source":"bilibili","query":BV,"read_article":True}
        self.assertEqual(web.clean_query(args),{**args,"read_article":False})
        self.assertEqual(cognition.preflight_packet({"web_lookup":{"allow":True,**args}})["web_lookup"]["query"],BV)
        for q in (URL,"BV123","site:example.com","password: abc","name@example.org"):
            self.assertIsNone(web.clean_query({"source":"bilibili","query":q}))
    def test_exact_match_no_fetch(self):
        rows=[web._item("other","https://www.bilibili.com/video/BV1234567890/","unrelated"),
              web._item("fake","https://example.org/video/"+BV,"fake"),
              web._item("video",URL+"?spm_id_from=tracking","indexed description")]
        with patch.object(web.exa_public,"search",return_value=rows) as idx,patch.object(web,"_https") as direct:
            out=web.search({"source":"bilibili","query":BV,"read_article":True},providers={"exa_mcp":True})
            self.assertEqual(out["status"],"selected")
            self.assertEqual([r["url"] for r in out["results"]],[URL])
            self.assertFalse(out["video_content_read"])
            self.assertFalse(out["subtitle_read"])
            self.assertEqual(out["evidence_kind"],"search_index_only")
            self.assertFalse(idx.call_args.kwargs["read_article"])
            direct.assert_not_called()
    def test_keyword_and_empty(self):
        rows=[web._item("video",URL,"description"),web._item("not video","https://www.bilibili.com/read/cv123","not video")]
        with patch.object(web,"_searxng",return_value=rows) as index:
            out=web.search({"source":"bilibili","query":"AI 足球"},port=8888)
            self.assertEqual(len(out["results"]),1)
            self.assertEqual(index.call_args.args[1],"site:bilibili.com/video/ AI 足球")
        self.assertEqual(web.search({"source":"bilibili","query":BV})["status"],"no_results")
    def test_availability(self):
        enabled={"SYNORA_WEB_ENABLED":"1","SYNORA_WEB_SOURCES":"auto","SYNORA_EXA_MCP_ENABLED":"1"}
        tool=web.configured_tools(enabled)[web.TOOL]
        self.assertIn("auto/bilibili",tool[0])
        with patch.object(web,"search",return_value={"status":"selected"}) as search:
            self.assertEqual(asyncio.run(tool[1]({"source":"bilibili","query":BV}))["status"],"selected")
            search.assert_called_once()
        disabled=web.configured_tools({"SYNORA_WEB_ENABLED":"1"})[web.TOOL]
        self.assertEqual(asyncio.run(disabled[1]({"source":"bilibili","query":BV}))["status"],"not_configured")

if __name__=="__main__":unittest.main()

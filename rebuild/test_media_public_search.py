import asyncio
import json
import tempfile
import unittest
from urllib.parse import urlsplit,parse_qs
from unittest.mock import patch
from rebuild import web_lookup as web

class PublicMediaTests(unittest.TestCase):
    def test_xivapi_literal_and_projection(self):
        result={"results":[{"sheet":"Item","row_id":2,"fields":{"Name":"Fire Shard","Description":"A tiny shard."}},
                           {"sheet":"Unknown","row_id":9,"fields":{"Name":"Not allowed"}}]}
        with patch.object(web,"_api",return_value=result) as api:
            r=web.search({"source":"xivapi","query":"Fire Shard"})
            self.assertEqual(r["status"],"selected")
            self.assertEqual(len(r["results"]),1)
            self.assertIn("Fire Shard",r["results"][0]["excerpt"])
            self.assertEqual(parse_qs(urlsplit(api.call_args.args[0]).query)["query"],['Name~"Fire Shard"'])
            self.assertEqual(r["results"][0]["url"],"https://v2.xivapi.com/api/sheet/Item/2?language=en")
        with patch.object(web,"_api") as api:
            self.assertEqual(web.search({"source":"xivapi","query":'a" +Name~"b'})["status"],"no_results")
            api.assert_not_called()
    def test_bangumi_public_subjects_only(self):
        data={"data":[{"id":10,"name":"A","name_cn":"作品","nsfw":False,"type":2,"date":"2025-01-01","rating":{"score":8,"total":30}},
                      {"id":11,"name":"Hidden","nsfw":True},{"id":12,"name":"Unknown"}]}
        with patch.object(web,"_api",return_value=data) as api:
            r=web.search({"source":"bangumi","query":"作品"})
            self.assertEqual(len(r["results"]),1)
            self.assertEqual(r["results"][0]["url"],"https://bgm.tv/subject/10")
            self.assertIn("评分：8",r["results"][0]["excerpt"])
            self.assertEqual(json.loads(api.call_args.kwargs["body"])["keyword"],"作品")
    def test_musicbrainz_projection_rate_and_literal(self):
        data={"recordings":[{"id":"00000000-0000-0000-0000-000000000001","title":"Song","artist-credit":[{"name":"Artist"}],"first-release-date":"2020-01-01","length":180000,"releases":[{"title":"Album"}]}]}
        with tempfile.TemporaryDirectory() as root,patch.object(web,"_api",return_value=data) as api:
            provider={"musicbrainz_rate_dir":root}
            r=web.search({"source":"musicbrainz","query":"Song: test"},providers=provider)
            self.assertEqual(r["status"],"selected")
            self.assertIn("Artist",r["results"][0]["excerpt"])
            self.assertIn("Album",r["results"][0]["excerpt"])
            self.assertEqual(parse_qs(urlsplit(api.call_args.args[0]).query)["query"],['recording:"Song\\: test"'])
            with self.assertRaises(RuntimeError):
                web.search({"source":"musicbrainz","query":"Song"},providers=provider)
            api.assert_called_once()
    def test_source_allowlist_and_no_private_queries(self):
        with tempfile.TemporaryDirectory() as root:
            env={"SYNORA_WEB_ENABLED":"1","SYNORA_WEB_SOURCES":"github,weather,xivapi,musicbrainz","SYNORA_DATA_DIR":root}
            desc,invoke=web.configured_tools(env)[web.TOOL]
            self.assertIn("source=github/musicbrainz/weather/xivapi",desc)
            with patch.object(web,"search",return_value={"status":"selected"}) as search:
                for args in [{"source":"bangumi","query":"作品"},{"source":"musicbrainz","query":"a@example.com"},{"source":"xivapi","query":"password: test"}]:
                    self.assertEqual(asyncio.run(invoke(args))["status"],"not_configured")
                search.assert_not_called()
                self.assertEqual(asyncio.run(invoke({"source":"xivapi","query":"Fire Shard"}))["status"],"selected")
                search.assert_called_once()
            del env["SYNORA_DATA_DIR"]
            desc,_=web.configured_tools(env)[web.TOOL]
            self.assertIn("source=github/weather/xivapi",desc)

if __name__=="__main__":
    unittest.main()

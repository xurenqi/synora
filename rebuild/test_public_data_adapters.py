import asyncio
import json
import unittest
from unittest.mock import patch
from rebuild import web_lookup as web

class ExtendedPublicDataTests(unittest.TestCase):
    def test_source_specific_and_missing_config(self):
        env={"SYNORA_WEB_ENABLED":"1","SYNORA_WEB_SOURCES":"github,wikipedia,weather,auto,news,fflogs,stocks"}
        description,invoke=web.configured_tools(env)[web.TOOL]
        self.assertIn("source=github/weather/wikipedia",description)
        with patch.object(web,"search") as search:
            for source,q in [("auto","hello"),("news","news"),("fflogs","Ab12cd34ef56gh78"),("stocks","AAPL")]:
                self.assertEqual(asyncio.run(invoke({"source":source,"query":q}))["status"],"not_configured")
            search.assert_not_called()
        for args in [{"source":"fflogs","query":"public reports"},
                     {"source":"stocks","query":"AAPL price"},
                     {"source":"weather","query":"123 Main Street"},
                     {"source":"weather","query":"email@example.com"}]:
            self.assertIsNone(web.clean_query(args))
        env.update(SYNORA_BRAVE_API_KEY="fake-brave-key",SYNORA_FFLOGS_CLIENT_ID="fake-client",SYNORA_FFLOGS_CLIENT_SECRET="fake-secret",SYNORA_ALPHA_VANTAGE_KEY="fake-stock-key")
        description,_=web.configured_tools(env)[web.TOOL]
        self.assertIn("source=auto/fflogs/github/news/stocks/weather/wikipedia",description)
        self.assertNotIn("fake-",description)

    def test_wikipedia_rest(self):
        with patch.object(web,"_api",return_value={"pages":[{"key":"Earth","title":"Earth","excerpt":"A planet"}]}) as api:
            result=web.search({"source":"wikipedia","query":"Earth"})
            self.assertEqual(result["results"][0]["url"],"https://en.wikipedia.org/wiki/Earth")
            self.assertIn("/w/rest.php/v1/search/page?",api.call_args.args[0])

    def test_weather_and_ambiguous_places(self):
        geo={"results":[{"name":"Singapore","country":"Singapore","latitude":1.29,"longitude":103.85}]}
        forecast={"timezone":"Asia/Singapore","current":{"time":"2026-12-06T15:00","temperature_2m":29,"relative_humidity_2m":70,"weather_code":2,"wind_speed_10m":9},
                  "daily":{"time":["2026-12-06"],"temperature_2m_min":[25],"temperature_2m_max":[30],"precipitation_probability_max":[30],"weather_code":[2]}}
        with patch.object(web,"_api",side_effect=[geo,forecast]) as api:
            result=web.search({"source":"weather","query":"Singapore"})
            self.assertEqual(api.call_count,2)
            self.assertIn("29°C",result["results"][0]["excerpt"])
            self.assertIn("Asia/Singapore",result["results"][0]["excerpt"])
        duplicate={"results":[{"name":"Singapore","country_code":"SG","latitude":1.29,"longitude":103.85},{"name":"Singapore","country_code":"SG","latitude":1.30,"longitude":103.86}]}
        with patch.object(web,"_api",side_effect=[duplicate,forecast]) as api:
            result=web.search({"source":"weather","query":"Singapore,SG"})
            self.assertIn("29°C",result["results"][0]["excerpt"])
            self.assertIn("countryCode=SG",api.call_args_list[0].args[0])
            self.assertEqual(api.call_count,2)
        geo={"results":[{"name":"Springfield","admin1":"Illinois"},{"name":"Springfield","admin1":"Missouri"}]}
        with patch.object(web,"_api",return_value=geo) as api:
            result=web.search({"source":"weather","query":"Springfield"})
            self.assertIn("Illinois",result["results"][0]["excerpt"])
            self.assertIn("Missouri",result["results"][0]["excerpt"])
            api.assert_called_once()

    def test_dominant_city_and_real_ambiguity(self):
        major={"name":"上海","country_code":"CN","admin1":"上海市","feature_code":"PPLA","population":24874500,"latitude":31.22,"longitude":121.46}
        minor={"name":"上海","country_code":"CN","admin1":"浙江","feature_code":"PPL","latitude":29.33,"longitude":121.06}
        forecast={"timezone":"Asia/Shanghai","current":{"time":"2026-12-06T16:00","temperature_2m":12,"relative_humidity_2m":70,"weather_code":2,"wind_speed_10m":9},
                  "daily":{"time":["2026-12-07"],"temperature_2m_min":[8],"temperature_2m_max":[13],"precipitation_probability_max":[30],"weather_code":[2]}}
        with patch.object(web,"_api",side_effect=[{"results":[major,minor]},forecast]) as api:
            result=web.search({"source":"weather","query":"上海"})
            self.assertEqual(api.call_count,2)
            self.assertIn("上海市",result["results"][0]["title"])
            self.assertIn("降水概率30%",result["results"][0]["excerpt"])
        for other in ({**minor,"population":500000},{**minor,"feature_code":"PPLA"},{**minor,"country_code":"US"}):
            with patch.object(web,"_api",return_value={"results":[major,other]}) as api:
                result=web.search({"source":"weather","query":"上海"})
                self.assertEqual(result["results"][0]["title"],"城市名称存在歧义")
                api.assert_called_once()

    def test_brave_web_and_news(self):
        providers={"brave_key":"fake-token"}
        row={"title":"Public source","url":"https://example.org/article","description":"Public text","page_age":"2026-12-05"}
        for source,body in [("auto",{"web":{"results":[row]}}),("news",{"results":[row]})]:
            with patch.object(web,"_api",return_value=body) as api:
                result=web.search({"source":source,"query":"public subject"},providers=providers)
                self.assertIn("Public text",result["results"][0]["excerpt"])
                self.assertNotIn("fake-token",json.dumps(result))
                self.assertEqual(api.call_args.kwargs["headers"]["X-Subscription-Token"],"fake-token")

    def test_fflogs_only_public(self):
        providers={"fflogs_id":"client","fflogs_secret":"secret"}
        args={"source":"fflogs","query":"Ab12cd34ef56gh78"}
        def report(visibility,**extra):
            return {"data":{"reportData":{"report":{"visibility":visibility,**extra}}}}
        for visibility in ("private","unlisted"):
            with patch.object(web,"_api",side_effect=[{"access_token":"fake-token"},report(visibility)]) as api:
                self.assertEqual(web.search(args,providers=providers)["results"],[])
                self.assertEqual(api.call_count,2)
        with patch.object(web,"_api",side_effect=[{"access_token":"fake-token"},report("public"),report("public",title="Public fight",startTime=123,fights=[{"id":1,"name":"Boss","kill":True,"startTime":0,"endTime":1000}])]) as api:
            result=web.search(args,providers=providers)
            self.assertEqual(api.call_count,3)
            self.assertIn("击杀",result["results"][0]["excerpt"])
            self.assertNotIn("fake-token",json.dumps(result))
        with patch.object(web,"_api",side_effect=[{"access_token":"fake-token"},report("public"),report("unlisted",title="Hidden")]):
            self.assertEqual(web.search(args,providers=providers)["results"],[])

    def test_stock_timestamp_and_no_secret(self):
        with patch.object(web,"_api",return_value={"Global Quote":{"01. symbol":"AAPL","05. price":"200","07. latest trading day":"2026-12-04"}}):
            result=web.search({"source":"stocks","query":"AAPL"},providers={"stocks_key":"fake-secret"})
            self.assertEqual(result["results"][0]["published_or_updated"],"2026-12-04")
            self.assertIn("非保证实时",result["results"][0]["excerpt"])
            self.assertNotIn("fake-secret",json.dumps(result))

if __name__=="__main__":
    unittest.main()

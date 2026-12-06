import asyncio
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import zipfile
from rebuild import bangumi_archive as bgm,web_lookup as web

class ArchiveTests(unittest.TestCase):
    def fixture(self,root):
        root=Path(root); archive=root/"dump.zip"; db=root/"anime.sqlite3"
        rows=[
            {"id":1,"type":2,"nsfw":False,"name":"葬送のフリーレン","name_cn":"葬送的芙莉莲","date":"2023-09-29","score":8.8,"rank":10,"summary":"公开动画简介","tags":[{"name":"奇幻","count":100}]},
            {"id":2,"type":2,"nsfw":False,"name":"葬送的芙莉莲 第二季","name_cn":"葬送的芙莉莲 第二季","score":8.1,"rank":20},
            {"id":3,"type":2,"nsfw":True,"name":"芙莉莲 非公开范围"},
            {"id":4,"type":2,"name":"芙莉莲 未标记"},
            {"id":5,"type":1,"nsfw":False,"name":"芙莉莲 漫画"},
            {"id":6,"type":2,"nsfw":False,"name":"ＡＢＣ","name_cn":"星空"}
        ]
        with zipfile.ZipFile(archive,"w") as z:
            z.writestr("subject.jsonlines","\n".join(json.dumps(x,ensure_ascii=False) for x in rows)+"\n")
        sha=hashlib.sha256(archive.read_bytes()).hexdigest()
        return archive,db,sha

    def test_import_and_title_search(self):
        with tempfile.TemporaryDirectory() as root:
            arc,db,sha=self.fixture(root)
            self.assertEqual(bgm.import_archive(arc,db,snapshot="2026-12-02",sha256=sha),3)
            self.assertTrue(bgm.ready(db))
            for q in ("葬送的芙莉莲","葬送のフリーレン","芙莉莲","芙莉"):
                r=bgm.search(db,q,web._item)
                self.assertEqual(r[0]["url"],"https://bgm.tv/subject/1")
                self.assertIn("2026-12-02",r[0]["excerpt"])
                self.assertIn("非实时",r[0]["excerpt"])
                self.assertIn("8.8",r[0]["excerpt"])
                self.assertIn("奇幻",r[0]["excerpt"])
            self.assertEqual(bgm.search(db,"abc",web._item)[0]["url"],"https://bgm.tv/subject/6")
            self.assertEqual(bgm.search(db,"不存在的作品",web._item),[])
            self.assertEqual(bgm.search(db,'芙莉莲" OR *',web._item),[])
            with bgm.connect(db) as conn:
                self.assertEqual(conn.execute("select count(*) from subject").fetchone()[0],3)
                with self.assertRaises(sqlite3.OperationalError):conn.execute("delete from subject")

    def test_failed_import_preserves_previous(self):
        with tempfile.TemporaryDirectory() as root:
            arc,db,sha=self.fixture(root)
            bgm.import_archive(arc,db,snapshot="2026-12-02",sha256=sha)
            before=db.read_bytes()
            with self.assertRaises(ValueError):
                bgm.import_archive(arc,db,snapshot="2026-12-03",sha256="0"*64)
            self.assertEqual(db.read_bytes(),before)
            with zipfile.ZipFile(arc,"w") as z:z.writestr("subject.jsonlines","invalid\n")
            sha=hashlib.sha256(arc.read_bytes()).hexdigest()
            with self.assertRaises(ValueError):bgm.import_archive(arc,db,snapshot="2026-12-03",sha256=sha)
            self.assertEqual(db.read_bytes(),before)

    def test_configured_local_source_no_network(self):
        with tempfile.TemporaryDirectory() as root:
            arc,db,sha=self.fixture(root)
            env={"SYNORA_WEB_ENABLED":"1","SYNORA_WEB_SOURCES":"github,bangumi"}
            desc,invoke=web.configured_tools(env)[web.TOOL]
            self.assertIn("source=github；",desc)
            self.assertEqual(asyncio.run(invoke({"source":"bangumi","query":"芙莉莲"}))["status"],"not_configured")
            bgm.import_archive(arc,db,snapshot="2026-12-02",sha256=sha)
            env["SYNORA_BANGUMI_ARCHIVE_DB"]=str(db)
            desc,invoke=web.configured_tools(env)[web.TOOL]
            self.assertIn("source=bangumi/github",desc)
            with patch.object(web,"_api") as api:
                r=asyncio.run(invoke({"source":"bangumi","query":"芙莉莲"}))
                self.assertEqual(r["status"],"selected")
                self.assertEqual(r["results"][0]["title"],"葬送的芙莉莲")
                self.assertEqual(asyncio.run(invoke({"source":"bangumi","query":"email@example.com"}))["status"],"not_configured")
                api.assert_not_called()

if __name__=="__main__":
    unittest.main()

"""Offline public anime catalogue from Bangumi's official Archive.

Separate from chat data, no user collections, no live API fallback.
Source: https://github.com/bangumi/Archive
Attribution: Bangumi contributors, CC BY-SA (https://bangumi.tv/about/copyright).
The database is a derived catalogue; preserve attribution/share-alike on redistribution.
"""
import argparse
from contextlib import closing
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import unicodedata
import zipfile

SCHEMA=1
MAX_LINE=2_000_000
MAX_SUBJECT_BYTES=3_000_000_000

def norm(s):
    return " ".join(unicodedata.normalize("NFKC",s).casefold().split())

def plain(value,limit):
    if not isinstance(value,str):return ""
    return " ".join(value.split())[:limit]

def date_value(s):
    return s if isinstance(s,str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}",s) else ""

def verify_sha(path,expected):
    if not re.fullmatch(r"[0-9a-f]{64}",expected):raise ValueError("expected SHA256")
    digest=hashlib.sha256()
    with open(path,"rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):digest.update(chunk)
    if digest.hexdigest()!=expected:raise ValueError("archive checksum mismatch")

def import_archive(archive,target,*,snapshot,sha256):
    if not date_value(snapshot):raise ValueError("snapshot date required")
    verify_sha(archive,sha256)
    target=Path(target)
    if target.is_symlink():raise ValueError("symlink target")
    target.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix=".bangumi-",suffix=".sqlite3",dir=target.parent)
    os.close(fd)
    count=0
    try:
        with sqlite3.connect(tmp) as db,zipfile.ZipFile(archive) as z:
            members=[m for m in z.infolist() if m.filename=="subject.jsonlines"]
            if len(members)!=1 or members[0].file_size>MAX_SUBJECT_BYTES:raise ValueError("invalid subject archive")
            db.executescript("""
            PRAGMA journal_mode=DELETE;
            PRAGMA user_version=1;
            CREATE TABLE metadata(snapshot TEXT NOT NULL,sha256 TEXT NOT NULL,source TEXT NOT NULL,license TEXT NOT NULL);
            CREATE TABLE subject(id INTEGER PRIMARY KEY,name TEXT NOT NULL,name_cn TEXT NOT NULL,norm_name TEXT NOT NULL,norm_cn TEXT NOT NULL,airdate TEXT NOT NULL,score REAL,rank INTEGER,summary TEXT NOT NULL,tags TEXT NOT NULL);
            CREATE INDEX subject_name ON subject(norm_name);
            CREATE INDEX subject_cn ON subject(norm_cn);
            CREATE VIRTUAL TABLE titles USING fts5(norm_name,norm_cn,content='subject',content_rowid='id',tokenize='trigram');
            """)
            with z.open(members[0]) as stream:
                while True:
                    line=stream.readline(MAX_LINE+1)
                    if not line:break
                    if len(line)>MAX_LINE:raise ValueError("oversized subject row")
                    row=json.loads(line)
                    if not isinstance(row,dict) or row.get("type")!=2 or row.get("nsfw") is not False:continue
                    ident=row.get("id")
                    name,cn=plain(row.get("name"),300),plain(row.get("name_cn"),300)
                    if type(ident) is not int or ident<=0 or not (name or cn):continue
                    score=row.get("score")
                    if type(score) not in (int,float) or not math.isfinite(score) or not 0<score<=10:score=None
                    rank=row.get("rank")
                    if type(rank) is not int or rank<=0:rank=None
                    tags=row.get("tags")
                    tags=[plain(t.get("name"),40) for t in tags[:8] if isinstance(t,dict)] if isinstance(tags,list) else []
                    db.execute("INSERT INTO subject VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (ident,name,cn,norm(name),norm(cn),date_value(row.get("date")),score,rank,plain(row.get("summary"),800)," / ".join(t for t in tags if t)))
                    count+=1
            if not count:raise ValueError("empty anime catalogue")
            db.execute("INSERT INTO titles(titles) VALUES('rebuild')")
            db.execute("INSERT INTO metadata VALUES(?,?,?,?)",(snapshot,sha256,"https://github.com/bangumi/Archive","CC BY-SA"))
            db.commit()
            if db.execute("PRAGMA quick_check").fetchone()[0]!="ok":raise ValueError("database check failed")
        os.chmod(tmp,0o644)
        # All readers keep the previous complete snapshot until atomic replacement.
        os.replace(tmp,target)
        return count
    finally:
        Path(tmp).unlink(missing_ok=True)

def connect(path):
    p=Path(path)
    if not p.is_file() or p.is_symlink():raise ValueError("archive unavailable")
    db=sqlite3.connect(p.resolve().as_uri()+"?mode=ro",uri=True,timeout=1)
    db.row_factory=sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    return db

def ready(path):
    if not path:return False
    try:
        with closing(connect(path)) as db:
            if db.execute("PRAGMA user_version").fetchone()[0]!=SCHEMA:return False
            row=db.execute("SELECT snapshot FROM metadata").fetchone()
            return bool(row and date_value(row["snapshot"]))
    except (ValueError,OSError,sqlite3.Error):return False

def search(path,q,item):
    from contextlib import closing
    q=norm(q)
    if not q:return []
    with closing(connect(path)) as db:
        meta=db.execute("SELECT snapshot FROM metadata").fetchone()
        if not meta:return []
        order=" ORDER BY CASE WHEN s.norm_cn=? OR s.norm_name=? THEN 0 ELSE 1 END, CASE WHEN s.rank IS NULL THEN 1 ELSE 0 END,s.rank,s.id LIMIT 4"
        if len(q)>=3:
            literal='"'+q.replace('"','""')+'"'
            rows=db.execute("SELECT s.* FROM titles JOIN subject s ON s.id=titles.rowid WHERE titles MATCH ?"+order,(literal,q,q)).fetchall()
        else:
            rows=db.execute("SELECT s.* FROM subject s WHERE instr(s.norm_cn,?)>0 OR instr(s.norm_name,?)>0"+order,(q,q,q,q)).fetchall()
        result=[]
        for r in rows:
            details=f"Bangumi Archive 离线快照 {meta['snapshot']}（非实时）；来源：Bangumi 贡献者，CC BY-SA；原名：{r['name']}；播出日期：{r['airdate'] or '未知'}；评分：{r['score'] if r['score'] is not None else '未知'}；排名：{r['rank'] or '未知'}；"
            if r['tags']:details+="标签："+r['tags'][:90]+"；"
            if r['summary']:details+="简介："+r['summary'][:180]
            result.append(item(r["name_cn"] or r["name"],"https://bgm.tv/subject/"+str(r["id"]),details))
        return result

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive")
    p.add_argument("database")
    p.add_argument("--snapshot",required=True)
    p.add_argument("--sha256",required=True)
    a=p.parse_args()
    print("Imported anime subjects:",import_archive(a.archive,a.database,snapshot=a.snapshot,sha256=a.sha256))

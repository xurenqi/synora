"""Ingestion-time context routing. Explicit-context fallback; no claim of general NLU.
An authenticated upstream adapter may supply content mode; raw text is not authority.
Candidate claims are stored separately and never become graph facts automatically.
"""
import json,re,hashlib
from graph import KINDS,key

VERSION="context-v1"
# Only leading, standalone document/paragraph cues. Never inspect embedded quotes as commands.
HEAD=re.compile(r"^\s*(?:【(虚构|小说|角色扮演|假设|引用|推测|现实|作文)】|(虚构故事|小说|角色扮演|假设|引用|推测|作文)[：:])")
MODES={"虚构":"fiction","小说":"fiction","虚构故事":"fiction","角色扮演":"fiction","假设":"hypothesis","引用":"quote","推测":"speculation","作文":"unknown","现实":"real"}
SELF=re.compile(r"^我(不喜欢|喜欢|擅长|居住在|住在|从事)([^，。！？；：、\n“”「」《》]{1,24})[。！]?$")
BAD=re.compile(r"可能|也许|假如|假设|如果|听说|好像|似乎|以前|曾经|将来|希望|想要|打算|但是|其实|并不|不一定|这句话|这件事|的话|是假的|不是|吗|吧|呢|说过|举例|角色|主角|写道|梦见")
def classify(body,mode="auto",role="user"):
    if mode not in KINDS|{"auto","mixed"}:raise ValueError("invalid mode")
    if role not in {"user","assistant","import"}:raise ValueError("invalid role")
    # Explicit application metadata may establish fiction etc.; real is source assertion,
    # never external verification. Assistant/import text cannot assert user identity.
    scope=mode if mode in KINDS else "unknown"
    if scope=="real" and role!="user":scope="unknown"
    out=[];cursor=0
    for line in body.splitlines(keepends=True):
        end=cursor+len(line)
        m=HEAD.match(line)
        if m and mode in {"auto","mixed"}:
            proposed=MODES[m.group(1) or m.group(2)]
            # Reality heading only authoritative in explicitly mixed-source mode.
            # In free-form fiction, a 'reality' cue cannot promote content.
            if proposed=="real":
                if mode=="mixed" and role=="user":scope="real"
            else:scope=proposed
        if out and out[-1]["nature"]==scope:out[-1]["end"]=end
        else:out.append(dict(start=cursor,end=end,nature=scope))
        cursor=end
    # Only standalone, simple first-person assertions in authenticated chat are
    # identified as reported real context, not independently verified facts.
    t=body.strip()
    if mode=="auto" and role=="user" and len(out)==1 and scope=="unknown" and SELF.fullmatch(t) and not BAD.search(t):
        out[0]["nature"]="real"
    return out

def candidates(body,spans,role):
    out=[]
    # A high precision proposal adapter, intentionally narrow; no arbitrary inference.
    if role!="user":return out
    for s in spans:
        if s["nature"]!="real":continue
        text=body[s["start"]:s["end"]]
        for m in re.finditer(r"[^。！？；\n]+[。！？；]?",text):
            raw=m.group();t=raw.strip()
            if not t or BAD.search(t):continue
            f=SELF.fullmatch(t)
            if not f:continue
            pred,obj=f.groups();obj=obj.strip()
            if not obj or obj.endswith(("的","了","吧","吗","呢")):continue
            a=s["start"]+m.start()+len(raw)-len(raw.lstrip())
            b=a+len(t)
            out.append(dict(start=a,end=b,subject="authenticated_user",predicate={"不喜欢":"喜欢","住在":"居住在"}.get(pred,pred),object=obj,polarity=-1 if pred=="不喜欢" else 1,evidence=body[a:b],status="proposed"))
    return out

class Pipeline:
    def __init__(self,graph,index):
        self.g=graph;self.index=index
        self.g.db.executescript("""
        CREATE TABLE IF NOT EXISTS ingest_jobs(
          owner TEXT,doc TEXT,fingerprint TEXT NOT NULL,annotation TEXT NOT NULL,
          state TEXT NOT NULL CHECK(state IN ('pending','ready')),
          PRIMARY KEY(owner,doc));
        CREATE TABLE IF NOT EXISTS claim_candidates(
          owner TEXT,doc TEXT,id TEXT,payload TEXT NOT NULL,
          PRIMARY KEY(owner,doc,id),
          FOREIGN KEY(owner,doc) REFERENCES documents(owner,id));
        """)
    def ingest(self,owner,doc,body,mode="auto",role="user"):
        if not isinstance(body,str) or not body.strip():raise ValueError("empty document")
        fp=key(VERSION,body,mode,role)
        old=self.g.db.execute("SELECT * FROM ingest_jobs WHERE owner=? AND doc=?",(owner,doc)).fetchone()
        if old:
            if old["fingerprint"]!=fp:raise ValueError("immutable source or annotation version")
            spans=json.loads(old["annotation"])
        else:
            spans=classify(body,mode,role)
            with self.g.db:
                self.g.db.execute("INSERT INTO ingest_jobs VALUES(?,?,?,?,?)",(owner,doc,fp,json.dumps(spans,ensure_ascii=False),"pending"))
        # Every retry checks exact immutable document + annotation, then resumes index.
        self.g.ingest(owner,doc,body,spans)
        proposals=candidates(body,spans,role)
        with self.g.db:
            for p in proposals:
                self.g.db.execute("INSERT OR IGNORE INTO claim_candidates VALUES(?,?,?,?)",(owner,doc,key(p),json.dumps(p,ensure_ascii=False)))
        worlds=sorted({r[0] for r in self.g.db.execute("SELECT DISTINCT world FROM nodes WHERE owner=? AND doc=?",(owner,doc))})
        builds={w:self.index.build(owner,w) for w in worlds}
        with self.g.db:
            self.g.db.execute("UPDATE ingest_jobs SET state='ready' WHERE owner=? AND doc=?",(owner,doc))
        return dict(state="ready",spans=spans,candidates=len(proposals),builds=builds)
    def proposals(self,owner,doc):
        return [json.loads(r[0]) for r in self.g.db.execute("SELECT payload FROM claim_candidates WHERE owner=? AND doc=? ORDER BY id",(owner,doc))]

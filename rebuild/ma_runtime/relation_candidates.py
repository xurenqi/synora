"""Derived source-bound relation candidates. Opt-in shadow data, not facts.

Surface labels are not entity identities. No automatic review or positive
inference from a negative relation. Source history remains authoritative.
The caller holds an authenticated owner scope and a source DB transaction.
"""
import re
from .. import ma_advisor, ma_history_sync

VERSION = 1
TABLE = "rebuild_ma_relation_candidates"
# Narrow initial grammar. Reuses the raw-bridge likes/owns predicates and
# adds explicit category/location assertions; labels remain unresolved.
_LABEL = r"[\u4e00-\u9fffA-Za-z0-9]{1,12}"
_RULES = (
    ("likes", -1, r"不喜欢|不爱吃|不爱喝"),
    ("likes", 1, r"喜欢|爱吃|爱喝|爱去"),
    ("owns", -1, r"没有|不拥有"),
    ("owns", 1, r"拥有|买了|有一(?:台|件|个|把|支|架)"),
    ("category", 1, r"属于|是一种"),
    ("located_in", 1, r"位于|坐落在"),
)
_EXCLUDED = re.compile(r"假设|如果|小说|故事|作文|虚构|梦见|猜测|可能|据说|听说|不确定|不知道|不是|[？?“”「」]")
_PATTERNS = tuple((p, v, re.compile(
    rf"(?P<a>{_LABEL}?)(?:{cue})(?P<b>{_LABEL})[。！!]?"
)) for p, v, cue in _RULES)


def extract(body):
    """One narrow standalone assertion per source; ambiguity stays unresolved."""
    if not isinstance(body, str) or len(body) > 80 or _EXCLUDED.search(body):
        return ()
    matches = []
    for pred, polarity, pattern in _PATTERNS:
        m = pattern.fullmatch(body)
        if not m:
            continue
        a, b = m.group("a", "b")
        # Prevent a negative cue being swallowed by the positive subject.
        if a.endswith(("不", "没")) or a == b:
            continue
        matches.append((a, pred, b, polarity, m.start(), m.end()))
    return tuple(matches) if len(matches) == 1 else ()


def init(db):
    db.execute(f"""CREATE TABLE IF NOT EXISTS {TABLE}(
      owner TEXT NOT NULL, ref TEXT NOT NULL, digest TEXT NOT NULL,
      version INTEGER NOT NULL, subject TEXT NOT NULL, predicate TEXT NOT NULL,
      object TEXT NOT NULL, polarity INTEGER NOT NULL CHECK(polarity IN(-1,1)),
      start INTEGER NOT NULL, end INTEGER NOT NULL,
      PRIMARY KEY(owner,ref))""")
    db.execute(f"""CREATE INDEX IF NOT EXISTS ma_relation_surface
      ON {TABLE}(owner,subject,predicate)""")


def exists(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                      (TABLE,)).fetchone() is not None


def invalidate(db, owner):
    if exists(db):
        db.execute(f"DELETE FROM {TABLE} WHERE owner=?", (owner,))


def _live(db, owner, ref):
    turn, sep, role = ref.rpartition(":")
    if not sep or role != "user":
        return None
    return ma_advisor._source(db, owner, turn, role)


def sync(db, owner, events):
    """Incremental bounded recent-window index; no raw body copy."""
    init(db)
    old = {r[0]: (r[1], r[2]) for r in db.execute(
        f"SELECT ref,digest,version FROM {TABLE} WHERE owner=?", (owner,))}
    keep = set()
    for event in ma_history_sync.safe_events(events):
        ref, body = event["id"], event["text"]
        if not ref.endswith(":user") or _live(db, owner, ref) != body:
            continue
        digest = ma_advisor._digest(body)
        if old.get(ref) == (digest, VERSION):
            keep.add(ref)
            continue
        db.execute(f"DELETE FROM {TABLE} WHERE owner=? AND ref=?", (owner,ref))
        for a, p, b, v, start, end in extract(body):
            db.execute(f"INSERT INTO {TABLE} VALUES(?,?,?,?,?,?,?,?,?,?)",
                       (owner,ref,digest,VERSION,a,p,b,v,start,end))
            keep.add(ref)
    for ref in old.keys() - keep:
        db.execute(f"DELETE FROM {TABLE} WHERE owner=? AND ref=?", (owner,ref))
    return len(keep)


def bundle(db, owner, subject, predicate, *, second=None, limit=3, allowed_refs=None):
    """Read unverified source bundles; exact-label joins are hypotheses only."""
    if type(limit) is not int or not 1 <= limit <= 4:
        raise ValueError("budget")
    out = dict(state="missing", evidence=[], paths=[], query_plan_verified=False,
               coverage_verified=False, identity_verified=False, sufficient=False)
    if not exists(db):
        return out

    def live_rows(label, pred):
        for row in db.execute(f"""SELECT ref,digest,subject,predicate,object,
          polarity,start,end FROM {TABLE} WHERE owner=? AND version=?
          AND subject=? AND predicate=? ORDER BY ref""",(owner,VERSION,label,pred)):
            ref,digest,a,p,b,v,start,end = row
            if allowed_refs is not None and ref not in allowed_refs:
                continue
            body = _live(db,owner,ref)
            if body is None or ma_advisor._digest(body) != digest:
                continue
            if not ma_history_sync.safe_events([dict(id=ref,text=body,parent="")]):
                continue
            if (a,p,b,v,start,end) not in extract(body):
                continue
            yield dict(ref=ref,digest=digest,subject=a,predicate=p,object=b,
                       polarity=v,start=start,end=end,quote=body[start:end],
                       status="unreviewed_source_candidate")

    first = list(live_rows(subject,predicate))
    def add_group(group):
        seen = {e["ref"] for e in out["evidence"]}
        add = [e for e in group if e["ref"] not in seen]
        if len(out["evidence"])+len(add) > limit:
            return False
        out["evidence"].extend(add)
        return True

    # Keep opposite claims, do not build positive paths through conflicts.
    conflicts = {e["object"] for e in first
                 if any(x["object"] == e["object"] and x["polarity"] != e["polarity"]
                        for x in first)}
    if conflicts:
        out["state"] = "candidate_conflict"
        for e in first:
            if e["object"] in conflicts:
                add_group([e])
        return out
    for e in first:
        if second and e["polarity"] == 1:
            next_rows = list(live_rows(e["object"],second))
            for f in next_rows:
                if f["polarity"] != 1 or f["ref"] == e["ref"]:
                    continue
                if any(x["object"] == f["object"] and x["polarity"] != f["polarity"]
                       for x in next_rows):
                    continue
                if add_group([e,f]):
                    out["paths"].append([e["ref"],f["ref"]])
        add_group([e])
    if out["evidence"]:
        out["state"] = "candidate_path" if out["paths"] else "candidate_only"
    return out


def shadow_query(db, owner, query, rows, visible, request):
    """Aggregate-only hypothetical bundle, no change to legacy candidates."""
    empty = dict(state="unsupported", evidence_count=0,path_count=0,
                 query_plan_verified=False,coverage_verified=False)
    if not exists(db) or not isinstance(query,str) or len(query)>100:
        return empty
    if re.search(r"以前|曾经|去年|现在|纠正|不是|不喜欢|不拥有|没有|谁|哪个人|比较|还是",query):
        return empty
    labels = [r[0] for r in db.execute(
        f"SELECT DISTINCT subject FROM {TABLE} WHERE owner=? AND version=?",
        (owner,VERSION)) if query.startswith(r[0])]
    if len(labels)!=1:
        return empty
    subject=labels[0]
    tail=query[len(subject):].rstrip("？?")
    first=None
    for pred,pattern in (("likes",r"喜欢|爱吃|爱喝|爱去"),
                         ("owns",r"拥有|买了|有"),
                         ("category",r"属于|是什么"),
                         ("located_in",r"位于|在哪里|在哪儿")):
        if re.match(pattern,tail):
            first=pred
            break
    if not first or not re.search(r"什么|哪[个种类里儿]|哪里|哪儿|何处",tail):
        return empty
    second=None
    if first in ("likes","owns"):
        if re.search(r"属于哪[一]?类|什么类别|哪种类型",tail):
            second="category"
        elif re.search(r"位于哪里|在哪个区域",tail):
            second="located_in"
    excluded=set(visible)|{request}
    allowed={r["id"] for r in rows if r["id"].rsplit(":",1)[0] not in excluded}
    result=bundle(db,owner,subject,first,second=second,allowed_refs=allowed)
    return dict(state=result["state"],evidence_count=len(result["evidence"]),
                path_count=len(result["paths"]),query_plan_verified=False,
                coverage_verified=False,identity_verified=False)

"""Derived source-bound relation candidates. Opt-in shadow data, not facts.

Surface labels are not entity identities. No automatic review or positive
inference from a negative relation. Source history remains authoritative.
The caller holds an authenticated owner scope and a source DB transaction.
"""
import re
from .. import ma_advisor, ma_history_sync

VERSION = 2
TABLE = "rebuild_ma_relation_candidates"
# Narrow initial grammar. Reuses the raw-bridge likes/owns predicates and
# adds explicit category/location assertions; labels remain unresolved.
_LABEL = r"[\u4e00-\u9fffA-Za-z0-9]{1,12}"
_RULES = (
    ("likes", -1, r"不喜欢|不爱吃|不爱喝"),
    ("likes", 1, r"喜欢|爱吃|爱喝"),
    ("visits", -1, r"不爱去|不喜欢去"),
    ("visits", 1, r"爱去|喜欢去"),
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
        if a.endswith(("不", "没")) or a == b or (pred == "likes" and b.startswith("去")):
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


def bundle(db, owner, subject, predicate, *, second=None, limit=3,
           allowed_refs=None, visible_refs=(), context_refs=None, polarity=None):
    """Tentative paths only; inspect conflicts before output projection.

    Only current scoped context participates. Visible evidence may block a
    proposed path but is never re-emitted. Names are not canonical identities.
    """
    if type(limit) is not int or not 1 <= limit <= 4:
        raise ValueError("budget")
    out = dict(state="missing", evidence=[], paths=[], query_plan_verified=False,
               coverage_verified=False, identity_verified=False, sufficient=False,
               conflict_count=0, ambiguous_count=0, visible_path_count=0)
    if not exists(db):
        return out
    visible_refs=set(visible_refs)
    def live_rows(label,pred):
        for row in db.execute(f"""SELECT g.ref,g.digest,g.subject,g.predicate,
          g.object,g.polarity,g.start,g.end,t.session FROM {TABLE} g
          JOIN rebuild_turns t ON t.id=substr(g.ref,1,length(g.ref)-5)
          WHERE g.owner=? AND g.version=? AND g.subject=? AND g.predicate=?
          ORDER BY t.created DESC,t.event DESC,g.ref""",(owner,VERSION,label,pred)):
            ref,digest,a,p,b,v,start,end,session=row
            if context_refs is not None and ref not in context_refs:
                continue
            body=_live(db,owner,ref)
            if body is None or ma_advisor._digest(body)!=digest:
                continue
            if not ma_history_sync.safe_events([dict(id=ref,text=body,parent="")]):
                continue
            if (a,p,b,v,start,end) not in extract(body):
                continue
            yield dict(ref=ref,digest=digest,subject=a,predicate=p,object=b,
                       polarity=v,start=start,end=end,quote=body[start:end],
                       session=session,status="unreviewed_source_candidate")
    def project(group):
        # A path needs each source either eligible for projection or already visible.
        if allowed_refs is not None and any(e["ref"] not in allowed_refs
                and e["ref"] not in visible_refs for e in group):
            return False
        seen={e["ref"] for e in out["evidence"]}
        add=[]
        for e in group:
            if e["ref"] not in seen and e["ref"] not in visible_refs:
                add.append({k:v for k,v in e.items() if k!="session"})
                seen.add(e["ref"])
        if len(out["evidence"])+len(add)>limit:
            return False
        out["evidence"].extend(add)
        return True
    def opposed(e,rows):
        return any(f["object"]==e["object"] and f["polarity"]!=e["polarity"] for f in rows)
    first=list(live_rows(subject,predicate))
    # Non-self named subjects spanning multiple sessions cannot be resolved
    # from the surface label. Preserve ambiguity and do not propose paths.
    if subject not in ("我","本人") and len({e["session"] for e in first})>1:
        out.update(state="ambiguous_subject",ambiguous_count=1)
        return out
    conflicts=set()
    conflict_groups={}
    singles=[]
    for e in first:
        if polarity is not None and e["polarity"]!=polarity:
            continue
        next_rows=list(live_rows(e["object"],second)) if second else []
        if second and not next_rows:
            if polarity is None:
                singles.append(e)  # preserve direct legacy inspection contract
            continue  # planned two-hop requests require both hops
        if opposed(e,first):
            conflicts.add(e["object"])
            conflict_groups[e["object"]]=[f for f in first if f["object"]==e["object"]]
            continue
        if not second or (polarity is None and e["polarity"]<0):
            singles.append(e)
            continue
        if len({f["session"] for f in next_rows})>1:
            out["ambiguous_count"]+=1
            continue
        joined=False
        for f in next_rows:
            if f["polarity"]!=1 or f["ref"]==e["ref"] or opposed(f,next_rows):
                continue
            if project([e,f]):
                # Do not expose visible references in shadow projection.
                path=[x["ref"] for x in (e,f) if x["ref"] not in visible_refs]
                joined=True
                if len(path)==2:
                    out["paths"].append(path)
                else:
                    out["visible_path_count"]+=1
        if not joined and polarity is None:
            singles.append(e)
    for group in conflict_groups.values():
        project(group)
    for e in singles:
        project([e])
    out["conflict_count"]=len(conflicts)
    if out["paths"] or out["visible_path_count"]:
        out["state"]="candidate_path_with_conflict" if conflicts else "candidate_path"
    elif conflicts:
        out["state"]="candidate_conflict"
    elif out["ambiguous_count"]:
        out["state"]="ambiguous_subject"
    elif out["evidence"]:
        out["state"]="candidate_only"
    return out


_QUERY = (
    ("visits",1,r"爱去|喜欢去"),
    ("likes",-1,r"不喜欢|不爱吃|不爱喝"),
    ("likes",1,r"喜欢|爱吃|爱喝"),
    ("owns",-1,r"不拥有|没有"),
    ("owns",1,r"拥有|买了|有"),
)
_CATEGORY = r"属于哪[一]?类|属于什么类别|是什么类别|是哪种类型"
_LOCATION = r"位于哪里|在哪个区域|在哪里|在哪儿|位于何处"
_GENERIC = r"东西|物品|事物"
def plan(tail):
    """Full-match narrow grammar; unknown attributes never become relations."""
    if re.fullmatch(_CATEGORY,tail):
        return "category",None,1
    if re.fullmatch(_LOCATION,tail):
        return "located_in",None,1
    for pred,pol,cue in _QUERY:
        if re.fullmatch(rf"(?:{cue})(?:什么|哪些|哪个)",tail):
            return pred,None,pol
        if re.fullmatch(rf"(?:{cue})的(?:{_GENERIC})(?:{_CATEGORY})",tail):
            return pred,"category",pol
        if re.fullmatch(rf"(?:{cue})的(?:{_GENERIC}|地方|书店|餐厅|店铺)(?:{_LOCATION})",tail):
            # Named/type-constrained place phrases are only supported for visits.
            if pred=="visits":
                return pred,"located_in",pol
    return None


def shadow_query(db,owner,query,rows,visible,request,*,include_refs=False):
    """Aggregate-only shadow diagnostics; no production selection changes."""
    empty=dict(state="unsupported",evidence_count=0,path_count=0,
               query_plan_verified=False,coverage_verified=False)
    if not exists(db) or not isinstance(query,str) or len(query)>100:
        return empty
    if re.search(r"以前|曾经|去年|现在|纠正|不是|谁|哪个人|比较|还是",query):
        return empty
    labels=[r[0] for r in db.execute(
        f"SELECT DISTINCT subject FROM {TABLE} WHERE owner=? AND version=?",
        (owner,VERSION)) if query.startswith(r[0])]
    if len(labels)!=1:
        return empty
    subject=labels[0]
    parsed=plan(query[len(subject):].rstrip("？?"))
    if parsed is None:
        return empty
    first,second,polarity=parsed
    visible=set(visible)
    context={r["id"] for r in rows if r["id"].rsplit(":",1)[0]!=request}
    # Visible turns were removed from some MA ranking snapshots; re-resolve
    # only explicit caller-supplied visible user refs inside authenticated scope.
    visible_refs={v+":user" for v in visible if v!=request
                  and _live(db,owner,v+":user") is not None}
    allowed={r for r in context if r.rsplit(":",1)[0] not in visible}
    result=bundle(db,owner,subject,first,second=second,polarity=polarity,
                  allowed_refs=allowed,visible_refs=visible_refs,
                  context_refs=context|visible_refs)
    summary=dict(state=result["state"],evidence_count=len(result["evidence"]),
                path_count=len(result["paths"]),query_plan_verified=False,
                coverage_verified=False,identity_verified=False,
                conflict_count=result["conflict_count"],ambiguous_count=result["ambiguous_count"],
                visible_path_count=result["visible_path_count"])
    if include_refs:
        summary["_refs"]=tuple(e["ref"] for e in result["evidence"])
    return summary

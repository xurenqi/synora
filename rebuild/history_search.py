"""Read-only current-session history retrieval. Scores measure lexical overlap, not truth.
All ranking stays local; only requested excerpts are returned to a model.
"""
from __future__ import annotations
import unicodedata

HISTORY_DESCRIPTION=(
    "读取本会话本轮之前已完成历史。role=user/assistant/either，order=oldest/latest/relevance。"
    "query=单关键词，空字符串读取首尾；或 keywords=多个关键词，match=any/all（或/且）。"
    "mode=exact（默认，字面）/fuzzy（词面近似）；模糊默认相关度排序。"
    "match_index=从1开始的匹配序号，limit=1至5，offset=从0开始的分页。"
    "turn=指定轮次（从1起），before/after=前后各0至2轮，role=either 可读取双方。"
    "分数0至1是词面相关度，不是概率，也不是向量语义。"
)

def history_query(args):
    if not isinstance(args,dict): return None
    keys={"role","order","query","keywords","match","mode","limit","offset","match_index","turn","before","after"}
    if set(args)-keys: return None
    role=args.get("role","user")
    mode=args.get("mode","exact")
    order=args.get("order","relevance" if mode=="fuzzy" else "oldest")
    match=args.get("match","any")
    if role not in ("user","assistant","either") or order not in ("oldest","latest","relevance") or mode not in ("exact","fuzzy") or match not in ("any","all"): return None
    if "turn" in args:
        if set(args)-{"turn","role","before","after"}: return None
        turn,before,after=args["turn"],args.get("before",0),args.get("after",0)
        if type(turn) is not int or not 1<=turn<=2**62: return None
        if any(type(n) is not int or not 0<=n<=2 for n in (before,after)): return None
        return {"turn":turn,"role":role,"before":before,"after":after}
    if "before" in args or "after" in args or ("query" in args and "keywords" in args): return None
    query=args.get("query","")
    if not isinstance(query,str) or len(query)>100 or (query and not query.strip()): return None
    words=args.get("keywords",[query] if query else [])
    if not isinstance(words,list) or len(words)>10 or ("keywords" in args and not words): return None
    if any(not isinstance(w,str) or not 1<=len(w.strip())<=100 for w in words): return None
    words=list(dict.fromkeys(words))
    if mode=="fuzzy" and not words: return None
    offset=args.get("offset",0);limit=args.get("limit",3 if words else 1)
    if type(offset) is not int or not 0<=offset<=2**62 or type(limit) is not int or not 1<=limit<=5: return None
    if "match_index" in args:
        i=args["match_index"]
        if type(i) is not int or not 1<=i<=2**62 or ("offset" in args and offset!=i-1) or ("limit" in args and limit!=1): return None
        offset=i-1;limit=1
    # Preserve the established exact single-keyword/first-last interface.
    if set(args)=={"order","role","query"} and order!="relevance": return dict(args)
    result={"order":order,"role":role,"mode":mode,"match":match,"offset":offset,"limit":limit}
    if "keywords" in args: result["keywords"]=words
    else: result["query"]=query
    return result

def _norm(s):
    return "".join(c for c in unicodedata.normalize("NFKC",s).casefold() if c.isalnum())

def _features(s):
    return set(s),{s[i:i+2] for i in range(len(s)-1)}

def _fuzzy(text,word):
    # Character/bigram coverage tolerates spacing, case and small spelling
    # differences. Extra surrounding text does not penalize a short match.
    if word in text: return 1.0
    a,b=_features(word); x,y=_features(text)
    if not a: return 0.0
    chars=len(a&x)/len(a)
    pairs=len(b&y)/len(b) if b else 0.0
    return round(.4*chars+.6*pairs,4) if b else .4*chars

def session_history(store,owner,event,args):
    args=history_query(args)
    if args is None: raise ValueError("invalid history query")
    role=args["role"]
    with store.transaction(write=False) as db:
        request=db.execute("""SELECT t.session FROM rebuild_turns t JOIN rebuild_sessions s ON s.id=t.session
            LEFT JOIN rebuild_session_options o ON o.session=s.id
            WHERE t.event=? AND s.owner=? AND o.deleted_at IS NULL""",(event,owner)).fetchone()
        if request is None: raise KeyError("session unavailable")
        params=(request["session"],event)
        prefix="""WITH history AS (
            SELECT prompt,answer,created,row_number() OVER (ORDER BY created,rowid) AS turn_number
            FROM rebuild_turns WHERE session=? AND state='done' AND event<?
        ) """
        total=db.execute("SELECT count(*) FROM rebuild_turns WHERE session=? AND state='done' AND event<?",params).fetchone()[0]
        columns={"user":("prompt",),"assistant":("answer",),"either":("prompt","answer")}[role]
        if "turn" in args:
            target=args["turn"]
            rows=db.execute(prefix+"SELECT *,1.0 AS score FROM history WHERE turn_number BETWEEN ? AND ? ORDER BY turn_number",
                            (*params,max(1,target-args["before"]),min(total,target+args["after"]))).fetchall() if target<=total else []
            result={"scope":"current_session_before_request","role":role,"turn":target,
                    "before":args["before"],"after":args["after"],"total_completed_turns":total,
                    "matched_turns":len(rows),"matches":[_item(r,role,[],None,mode="exact") for r in rows],
                    "target_found":target<=total}
            return result
        query=args.get("query","")
        words=args.get("keywords",[query] if query else [])
        mode=args.get("mode","exact");match=args.get("match","any")
        offset=args.get("offset",0);limit=args.get("limit",3 if words else 1);order=args["order"]
        # SQLite ranks locally, never materializing the full archive in the prompt.
        # A scalar score only sees the allowed roles of the current session.
        normalized=[_norm(w) for w in words]
        def score(*texts):
            if not words: return 1.0
            if mode=="exact":
                hits=[float(any(w in t for t in texts)) for w in words]
            else:
                ts=[_norm(t) for t in texts]
                hits=[max((_fuzzy(t,w) for t in ts),default=0.0) if w else float(any(raw in t for t in texts))
                      for w,raw in zip(normalized,words)]
            return round(min(hits) if match=="all" else max(hits),4)
        if not words:
            predicate="1=1";p=();sql_score="1.0"
        elif mode=="exact":
            groups=["("+" OR ".join("instr("+c+",?)>0" for c in columns)+")" for w in words]
            predicate=(" AND " if match=="all" else " OR ").join(groups)
            p=tuple(w for w in words for _ in columns)
            sql_score="1.0"
        else:
            db.create_function("history_score",len(columns),score,deterministic=True)
            sql_score="history_score("+",".join(columns)+")";predicate="score>0";p=()
        # Exact queries use SQLite instr; fuzzy scores are materialized once per
        # row within each local SQL statement. No text leaves the process.
        ranked=prefix+", scored AS MATERIALIZED (SELECT *, "+sql_score+" AS score FROM history)"
        count=db.execute(ranked+" SELECT count(*) FROM scored WHERE "+predicate,(*params,*p)).fetchone()[0]
        ordering={"oldest":"turn_number ASC","latest":"turn_number DESC","relevance":"score DESC,turn_number DESC"}[order]
        rows=db.execute(ranked+" SELECT * FROM scored WHERE "+predicate+" ORDER BY "+ordering+" LIMIT ? OFFSET ?",
                        (*params,*p,limit,offset)).fetchall()
        matches=[_item(r,role,words,offset+i+1,mode=mode) for i,r in enumerate(rows)]
    result={"scope":"current_session_before_request","order":order,"role":role,"query":query,
            "total_completed_turns":total,"matched_turns":count,"matches":matches,
            "literal_match_only":bool(words) and mode=="exact","mode":mode,"match":match,
            "offset":offset,"limit":limit,"has_more":offset+len(rows)<count,
            "score_type":"lexical_similarity" if mode=="fuzzy" else "literal_match"}
    if "keywords" in args: result["keywords"]=words
    return result

def _item(row,role,words,index,*,mode):
    # Bound total context per lookup (up to five turns). Keep a hit in the
    # excerpt whenever possible, and explicitly mark omissions.
    def excerpt(text):
        offsets=[text.find(w) for w in words if w in text]
        offset=max(0,min(offsets)-300) if offsets else 0
        size=1000
        offset=min(offset,max(0,len(text)-size))
        return {"text":text[offset:offset+size],"truncated":offset>0 or len(text)>offset+size}
    item={"turn_number":row["turn_number"],"created_at":row["created"]}
    if index is not None:
        item["match_index"]=index
        item["score"]=row["score"]
    if role in ("user","either"): item["user"]=excerpt(row["prompt"])
    if role in ("assistant","either"): item["assistant"]=excerpt(row["answer"])
    return item

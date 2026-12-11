"""Readable concept projection prototype, separate from MA ranking and facts.

Uses existing scoped recent source events. Concepts are lexical labels, never
canonical people/entities. Co-occurrence and turn transitions are observations,
not claims about truth or actual activation. Optional local Jieba only.
"""
from collections import Counter
from itertools import combinations
from math import isfinite
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import re
import time

MAX_EVENTS = 256
MAX_TEXT = 2048
MAX_WORDS = 24
MAX_NODES = 600
MAX_EDGES = 2400
STOP = frozenset("这个 那个 什么 怎么 如何 为什么 时候 事情 东西 情况 问题 方面 内容 方式 方法 结果 感觉 意思 目前 现在 之前 之后 一下 一个 我们 你们 他们 自己 大家 进行 可以 需要 可能 知道 这里 那里 用户 助手".split())
WORD = re.compile(r"[\u3400-\u9fff]{2,24}|[A-Za-z][A-Za-z0-9_+.-]{1,39}", re.ASCII)


def concepts(text):
    """POS-filtered whole words. HMM off prevents unverified invented labels."""
    from jieba import posseg
    seen = set()
    out = []
    for token in posseg.cut(text[:MAX_TEXT], HMM=False):
        word, tag = token.word.strip(), token.flag
        if not WORD.fullmatch(word) or word in STOP:
            continue
        if not (tag.startswith("n") or tag == "eng" or tag == "vn"):
            continue
        if word not in seen:
            seen.add(word)
            out.append(word)
        if len(out) == MAX_WORDS:
            break
    return tuple(out)


def _id(label):
    return hashlib.sha256(label.encode()).hexdigest()


# Display-only function words; never remove these from the MA index.
GROUP_GENERIC=frozenset("是 的 了 吗 呢 啊 吧 嗯 哦 我 你 他 她 它 这 那 有 不 就 也 都 还 很 在 和 与 为 得 地 the a an is are i you and or".split())


def communities(nodes, edges, source_events):
    """Deterministic weighted greedy modularity, not semantic identity.

    Merge gain: cross_weight/m - degree_a*degree_b/(2*m*m).
    Each evidence family is normalized separately before combination;
    display-only hub attenuation uses document frequency and function words.
    For a single exchange use connected components (too little evidence
    to infer stable topical subdivisions). Retain every original graph edge.
    Reference: Clauset-Newman-Moore (2004), arXiv:cond-mat/0408187.
    """
    from math import log1p, sqrt
    byid={n["id"]:n for n in nodes}
    if not nodes:
        return [],{}
    ids=sorted(byid)
    family_mass=Counter()
    pairs=Counter()
    for e in edges:
        a,b=sorted((e["source"],e["target"]))
        if a!=b and e["weight"]>0:
            pairs[a,b,e["kind"]]+=e["weight"]
            family_mass[e["kind"]]+=e["weight"]
    def specificity(k):
        n=byid[k]
        return (1+log1p(source_events/max(1,n["weight"]))) * (.18 if n["label"].lower() in GROUP_GENERIC else 1.)
    info={k:specificity(k) for k in ids}
    adj={k:{} for k in ids}
    for (a,b,kind),w in sorted(pairs.items()):
        # Independent family normalization, co-occurrence favored over
        # temporal proximity for display grouping only (not MA evidence).
        mass=w/family_mass[kind]*(.8 if kind=="cooccurrence" else .2)
        mass*=sqrt(info[a]*info[b])
        adj[a][b]=adj[a].get(b,0.)+mass
        adj[b][a]=adj[a][b]
    degree={k:sum(adj[k].values()) for k in ids}
    total=sum(degree.values())/2
    groups={k:{k} for k in ids}
    links={k:dict(v) for k,v in adj.items()}
    if source_events<=2:
        # Connected components, including isolated words.
        groups={}
        remaining=set(ids)
        while remaining:
            k=min(remaining);remaining.remove(k)
            members={k};todo=[k]
            while todo:
                for v in sorted(adj[todo.pop()].keys() & remaining):
                    remaining.remove(v);members.add(v);todo.append(v)
            groups[k]=members
    elif total>0:
        mass=dict(degree)
        # At most N-1 merges and E intercommunity links. Deterministic tie
        # order and positive gains avoid arbitrary forced cluster counts.
        while True:
            best=None;gain=1e-12
            for a in sorted(links):
                for b,w in links[a].items():
                    if b<=a:continue
                    delta=w/total-mass[a]*mass[b]/(2*total*total)
                    if delta>gain or (best is not None and delta==gain and (a,b)<best):
                        gain=delta;best=(a,b)
            if best is None:break
            a,b=best
            groups[a].update(groups.pop(b))
            mass[a]+=mass.pop(b)
            links[a].pop(b,None)
            for c,w in list(links.pop(b).items()):
                if c==a:continue
                links[c].pop(b,None)
                links[a][c]=links[a].get(c,0.)+w
                links[c][a]=links[a][c]
    out=[];membership={}
    for members in groups.values():
        def rank(k):
            n=byid[k]
            internal=sum(w for v,w in adj[k].items() if v in members)
            return (n["label"].lower() in GROUP_GENERIC,
                    -internal*info[k],-info[k],-n["weight"],n["label"],k)
        ordered=sorted(members,key=rank)
        root=ordered[0]
        names=[byid[k]["label"] for k in ordered if byid[k]["label"].lower() not in GROUP_GENERIC][:2]
        label=" / ".join(names or [byid[root]["label"]])
        out.append(dict(root=root,size=len(members),label=label))
        for k in members:membership[k]=root
    out.sort(key=lambda g:(-g["size"],g["label"],g["root"]))
    return out,membership


def project(events, *, day, max_nodes=MAX_NODES, max_edges=MAX_EDGES, edge_kind='all', focus_refs=()):
    if not 1 <= max_nodes <= MAX_NODES or not 1 <= max_edges <= MAX_EDGES:
        raise ValueError("invalid graph bounds")
    if edge_kind not in ("all","cooccurrence","concept_transition") or not isfinite(day):
        raise ValueError("invalid projection mode")
    # Every event is already source-scoped, filtered and ordered by the caller.
    events = list(events)[-MAX_EVENTS:]
    from os import environ
    lexical=environ.get("SYNORA_MA_TOKENIZER","bigram")=="lexical"
    mapping={}
    if lexical:
        from .ma_runtime.lexical_adapter import prepare, VERSION
        version=VERSION
        if events:mapping,version=prepare(events,None,None)
    else:
        version="jieba-concept-v1"
    terms = {}
    frequency = Counter()
    cooccur = Counter()
    transitions = Counter()
    counts = Counter()
    for row in events:
        # Same tokenization and owner evidence as the MA index; the
        # concept display retains its own stop words and node budget.
        words=tuple(w for w in mapping[row["text"]] if w not in STOP and
                    (WORD.fullmatch(w) or (len(w)==1 and w.isalnum())))[:MAX_WORDS] if lexical else concepts(row["text"])
        frequency.update(words)
        for a,b in combinations(sorted(words), 2):
            cooccur[a,b] += 1
        prior = terms.get(row["parent"], ())
        if words:
            # Same decay convention and mass allocation as the existing MA
            # transition engine, recomputed at lexical concept granularity.
            decay = 2 ** (-(max(day, row["day"])-row["day"])/30)
            for a in prior:
                counts[a] += decay
                for b in words:
                    if a != b:
                        transitions[a,b] += decay / len(words)
        terms[row["id"]] = words
    # Keep stronger evidence first without pretending the two weights have
    # the same meaning. Co-occurrence rank uses normalized mutual coverage;
    # transitions retain their own independently calculated numeric scale.
    candidates = []
    for (a,b), n in cooccur.items():
        weight = n / (frequency[a] * frequency[b])**.5
        candidates.append((weight, a,b, "cooccurrence", n, None))
    for (a,b), mass in transitions.items():
        raw = .7 * mass / (counts[a]+2)
        candidates.append((raw/.7, a,b,"concept_transition",None,raw))
    # Reserve half of the display budget for each family before filling the
    # remainder. Never compare their raw magnitudes as calibrated evidence.
    families = []
    for kind in ("cooccurrence","concept_transition"):
        if edge_kind in ("all",kind):
            families.append(sorted((v for v in candidates if v[3]==kind),
                                   key=lambda v:(-v[0],v[1],v[2])))
    from itertools import zip_longest
    candidates = [v for pair in zip_longest(*families) for v in pair if v is not None]
    # Focus is observed source vocabulary, NOT a recorded MA activation.
    focus_refs=set(focus_refs)
    earlier={w for ref,words in terms.items() if ref not in focus_refs for w in words}
    focus_words=list(dict.fromkeys(w for ref,words in terms.items()
                                  if ref in focus_refs for w in words))
    focus_words.sort(key=lambda w:(w in earlier,frequency[w],w))
    focus_words=focus_words[:max_nodes]
    focus_set=set(focus_words)
    if focus_set:
        # Retain edges incident to focused vocabulary in the display budget.
        # Stable partition preserves the existing per-family relative ordering.
        candidates.sort(key=lambda e:not (e[1] in focus_set or e[2] in focus_set))
    picked = set(focus_words)
    edges = []
    for w,a,b,kind,n,raw in candidates:
        if len(edges) >= max_edges:
            break
        if len(picked | {a,b}) > max_nodes:
            continue
        picked.update((a,b))
        edges.append(dict(source=_id(a),target=_id(b),weight=w,kind=kind,
                          source_count=n,raw_weight=raw,directed=kind=="concept_transition"))
    for label,n in sorted(frequency.items(),key=lambda v:(-v[1],v[0])):
        if len(picked)>=max_nodes:
            break
        picked.add(label)
    nodes = [dict(id=_id(w),label=w,kind="lexical_concept",weight=frequency[w],memoryIds=[]) for w in sorted(picked)]
    groups,membership=communities(nodes,edges,len(events))
    for node in nodes:node["group_id"]=membership[node["id"]]
    return dict(status="ready" if nodes else "empty",mode="concept",
                scope="recent_source_concept_projection",nodes=nodes,edges=edges,groups=groups,
                total_nodes=len(frequency),total_directed_pairs=len(transitions),edge_kind=edge_kind,
                omitted_nodes=len(frequency)-len(nodes),omitted_edges=len(candidates)-len(edges),
                source_events=len(events),tokenizer=version,activation=[],activation_status="not_recorded",
                identity_verified=False,weight_kind="typed_concept_projection",
                focus_nodes=[_id(w) for w in focus_words],
                focus_status="source_words" if focus_words else "not_recorded",
                group_method="weighted_modularity_v1" if len(events)>2 else "connected_components")


def collect(db, owner, *, now=None, session=None):
    """Read only the existing authorized recent source window."""
    from . import ma_advisor, ma_history_sync
    if not isinstance(owner,str) or not owner:
        raise PermissionError("authenticated owner required")
    now=time.time() if now is None else now
    events=ma_history_sync.safe_events(ma_advisor.history(db,owner,"",before=now,session=session))
    return [dict(id=r["id"],parent=r["parent"],day=r["day"],text=r["text"][:MAX_TEXT])
            for r in events[-MAX_EVENTS:]], now/86400



def collect_scoped(db, owner, *, now=None, session=None, turn=None, single_turn=False):
    """Display-only source selection. Keep the retrieval/index window unchanged.

    Global uses round-robin depth across authorized sessions, so a busy
    conversation cannot crowd out every older conversation. Counts describe
    selected source turns before sensitive-text filtering; they are not a
    claim of full-history graph coverage.
    """
    from . import ma_advisor, ma_history_sync
    if not isinstance(owner,str) or not owner:
        raise PermissionError("authenticated owner required")
    now=time.time() if now is None else now
    where="""s.owner=? AND t.state='done' AND t.created<=?
        AND NOT EXISTS (SELECT 1 FROM rebuild_session_options o
            WHERE o.session=s.id AND o.deleted_at IS NOT NULL)"""
    params=(owner,now)
    if session is not None:
        where+=" AND t.session=?"
        params+=(session,)
    join=" FROM rebuild_turns t JOIN rebuild_sessions s ON s.id=t.session WHERE "
    if single_turn and (session is None or turn is None):
        raise ValueError("single turn requires current session and turn")
    if turn is not None:
        if session is None:
            raise ValueError("turn requires current session")
        anchor=db.execute("SELECT t.created,t.event,t.id"+join+where+" AND t.id=?",
                          (*params,turn)).fetchone()
        if anchor is None:
            raise PermissionError("turn unavailable")
        if single_turn:
            where+=" AND t.id=?"
            params+=(turn,)
        else:
            where+=" AND (t.created,t.event,t.id)<=(?,?,?)"
            params+=tuple(anchor)
    total=db.execute("SELECT count(*),count(DISTINCT t.session)"+join+where,params).fetchone()
    # Within each session the chosen rows are a contiguous recent prefix.
    # Rank by depth first, then time, so no synthetic cross-session edges.
    rows=db.execute("""WITH ranked AS (
        SELECT t.id,t.session,t.prompt,t.answer,t.created,t.event,
            row_number() OVER (PARTITION BY t.session
                ORDER BY t.created DESC,t.event DESC,t.id DESC) AS depth"""
        +join+where+""")
        SELECT id,session,prompt,answer,created,event FROM ranked
        ORDER BY depth,created DESC,event DESC,id DESC LIMIT ?""",
        (*params,min(ma_advisor.MAX_TURNS,MAX_EVENTS//2))).fetchall()
    events=[]
    tails={}
    for row in sorted(rows,key=lambda r:(r["created"],r["event"],r["id"])):
        for role,field in (("user","prompt"),("ai","answer")):
            body=row[field]
            if not isinstance(body,str) or not body.strip():
                continue
            ref=row["id"]+":"+role
            events.append(dict(id=ref,parent=tails.get(row["session"],""),
                               day=row["created"]/86400,text=body))
            tails[row["session"]]=ref
    events=ma_history_sync.safe_events(events)
    selected_sessions=len({row["session"] for row in rows})
    coverage=dict(scope="turn" if single_turn else "current" if session is not None else "global",
                  selected_turns=len(rows),total_turns=total[0],
                  selected_sessions=selected_sessions,total_sessions=total[1],
                  source_events=len(events),
                  as_of_turn=turn is not None,
                  complete_source_selection=len(rows)==total[0])
    return [dict(e,text=e["text"][:MAX_TEXT]) for e in events],now/86400,coverage


def unavailable(status):
    return dict(status=status,mode="concept",nodes=[],edges=[],groups=[],
                activation=[],activation_status="not_recorded")


def isolated(events, *, day, edge_kind="all", python=None, mode="concept", focus_refs=()):
    """One transient child system-wide; no raw data in args or disk cache.
    The read transaction must have ended before this function is called.
    """
    import fcntl
    import os
    import stat
    if edge_kind not in ("all","cooccurrence","concept_transition") or mode not in ("concept","raw"):
        raise ValueError("invalid projection mode")
    # Private directory provisioned by the process owner; no shared world-
    # writable lock file or symlink traversal.
    lock_dir=Path("/tmp") / ("synora-concept-lock-"+str(os.getuid()))
    try:
        lock_dir.mkdir(mode=0o700,exist_ok=True)
        st=lock_dir.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:
            return unavailable("concept_unavailable")
        fd=os.open(lock_dir/"worker.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    except OSError:
        return unavailable("concept_unavailable")
    try:
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            return unavailable("concept_busy")
        packet=json.dumps(dict(events=events,day=day,edge_kind=edge_kind,mode=mode,focus_refs=list(focus_refs)),ensure_ascii=False)
        if len(packet.encode())>4*1024*1024:
            return unavailable("concept_unavailable")
        with TemporaryDirectory(prefix="synora-concept-") as tmp:
            env={**os.environ,"TMPDIR":tmp,"PYTHONDONTWRITEBYTECODE":"1"}
            try:
                child=subprocess.run([python or sys.executable,"-m","rebuild.ma_concept_map"],
                                     input=packet,text=True,capture_output=True,timeout=12,env=env)
                if child.returncode or len(child.stdout)>3*1024*1024:
                    return unavailable("concept_unavailable")
                out=json.loads(child.stdout)
                if out.get("mode")!=mode or len(out["nodes"])>MAX_NODES or len(out["edges"])>MAX_EDGES:
                    return unavailable("concept_unavailable")
                return out
            except (OSError,subprocess.SubprocessError,ValueError,KeyError,TypeError):
                return unavailable("concept_unavailable")
    finally:
        os.close(fd)


def view(db, owner, *, now=None):
    events,day=collect(db,owner,now=now)
    return project(events,day=day)


if __name__=="__main__":
    packet=json.load(sys.stdin)
    try:
        if packet.get("mode")=="raw":
            from . import ma_persistent, ma_star_map
            if packet["events"]:
                state=ma_persistent.invoke("sync",None,events=packet["events"])["state"]
                result=ma_star_map.project(state,packet["day"])
            else:result=ma_star_map._empty("empty")
            result.update(mode="raw",scope="session_recomputed_transition_index",source_events=len(packet["events"]))
        else:result=project(packet["events"],day=packet["day"],edge_kind=packet["edge_kind"],focus_refs=packet.get("focus_refs",()))
    except ImportError:
        result=unavailable("concept_unavailable")
    print(json.dumps(result,ensure_ascii=False,allow_nan=False))

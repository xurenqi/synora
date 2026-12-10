"""Readable concept projection prototype, separate from MA ranking and facts.

Uses existing scoped recent source events. Concepts are lexical labels, never
canonical people/entities. Co-occurrence and turn transitions are observations,
not claims about truth or actual activation. Optional local Jieba only.
"""
from collections import Counter
from itertools import combinations
from math import exp, log
import hashlib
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


def project(events, *, day, max_nodes=MAX_NODES, max_edges=MAX_EDGES):
    if not 1 <= max_nodes <= MAX_NODES or not 1 <= max_edges <= MAX_EDGES:
        raise ValueError("invalid graph bounds")
    # Every event is already source-scoped, filtered and ordered by the caller.
    events = list(events)[-MAX_EVENTS:]
    terms = {}
    frequency = Counter()
    cooccur = Counter()
    transitions = Counter()
    counts = Counter()
    for row in events:
        words = concepts(row["text"])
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
    candidates.sort(key=lambda v:(-v[0],v[1],v[2],v[3]))
    picked = set()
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
    # Connected components are genuine separate groups; no fabricated bridge.
    adj = {n["id"]:set() for n in nodes}
    for edge in edges:
        a,b=edge["source"],edge["target"]
        adj[a].add(b);adj[b].add(a)
    groups=[]
    pending=set(adj)
    byid={n["id"]:n for n in nodes}
    while pending:
        start=min(pending)
        todo=[start]
        pending.remove(start)
        group=[]
        while todo:
            a=todo.pop()
            group.append(a)
            for b in sorted(adj[a]&pending):
                pending.remove(b)
                todo.append(b)
        root=min(group,key=lambda k:(-len(adj[k]),-byid[k]["weight"],byid[k]["label"]))
        groups.append(dict(root=root,size=len(group),label=byid[root]["label"]))
    groups.sort(key=lambda g:(-g["size"],g["label"],g["root"]))
    return dict(status="ready" if nodes else "empty",mode="concept",
                scope="recent_source_concept_projection",nodes=nodes,edges=edges,groups=groups,
                total_nodes=len(frequency),total_directed_pairs=len(transitions),
                omitted_nodes=len(frequency)-len(nodes),omitted_edges=len(candidates)-len(edges),
                source_events=len(events),activation=[],activation_status="not_recorded",
                identity_verified=False,weight_kind="typed_concept_projection")


def view(db, owner, *, now=None):
    from . import ma_advisor, ma_history_sync
    if not isinstance(owner,str) or not owner:
        raise PermissionError("authenticated owner required")
    now=time.time() if now is None else now
    events=ma_history_sync.safe_events(ma_advisor.history(db,owner,"",before=now))
    return project(events,day=now/86400)

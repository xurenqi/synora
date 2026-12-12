"""Local dialogue-type learning, scoped to an owner and real MA receipts.

No model calls, no invented correctness labels, no hard type exclusions.
Observed projection is a weak usage signal, not proof that the answer is true.
Explicit existing MA ratings and teacher reviews are independent signals.
"""
from __future__ import annotations
from collections import Counter,defaultdict
import json,math,os,re
from . import dialogue_types as dt,ma_advisor,ma_learning

WINDOW=96
HISTORY=128
LIMIT=.10
MODES=("shadow","review")

def mode():
    value=os.environ.get("SYNORA_DIALOGUE_TYPE_LEARNING","off")
    return value if value in MODES else "off"

def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS rebuild_dialogue_type_feedback(
        turn TEXT PRIMARY KEY REFERENCES rebuild_turns(id) ON DELETE CASCADE,
        owner TEXT NOT NULL,event INTEGER NOT NULL,version INTEGER NOT NULL,
        state TEXT NOT NULL,offers TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS rebuild_type_feedback_owner ON rebuild_dialogue_type_feedback(owner,event)")

def capture(db,owner,request,event):
    """One outcome per completed opt-in dialogue turn, even without a tag/offer."""
    t=db.execute("""SELECT t.prompt,t.provider,e.payload
        FROM rebuild_turns t JOIN rebuild_sessions s ON s.id=t.session
        JOIN events e ON e.seq=t.event WHERE t.id=? AND t.event=? AND s.owner=?
        AND e.actor=? AND t.state='done'""",(request,event,owner,owner)).fetchone()
    if not t or t["provider"]!=dt.PROVIDER:return
    payload=json.loads(t["payload"])
    if payload.get("dialogue_types_version")!=dt.VERSION or payload.get("dialogue_type_learning") not in MODES:return
    tags=dt.read(db,owner,[request])
    offers=[]
    projected={}
    qwen_selected={}
    if ma_learning.exists(db):
        for e in db.execute("""SELECT topic,payload FROM events WHERE actor=?
            AND topic IN ('rebuild.ma.selection','rebuild.ma.direct_projection')
            AND json_extract(payload,'$.chat_event')=? ORDER BY seq""",(owner,event)):
            p=json.loads(e["payload"])
            if e["topic"]=="rebuild.ma.direct_projection" or p.get("status")=="projected":
                if isinstance(p.get("ref"),str) and isinstance(p.get("digest"),str):
                    projected[p["ref"]]=p["digest"]
                    if e["topic"]=="rebuild.ma.selection" and p.get("selector")=="qwen":
                        qwen_selected[p["ref"]]=p["digest"]
        for row in db.execute("""SELECT * FROM rebuild_ma_offer WHERE owner=? AND request=?
                ORDER BY rowid LIMIT 5""",(owner,request)):
            if ma_learning.valid(db,owner,row):
                offers.append({"ref":row["ref"],"source_turn":row["source_turn"],"role":row["role"],
                    "source_digest":row["source_digest"],"cue_digest":row["cue_digest"],
                    "projected":projected.get(row["ref"])==row["source_digest"],
                    "qwen_selected":qwen_selected.get(row["ref"])==row["source_digest"]})
    state=("untagged" if request+":user" not in tags else "no_candidate" if not offers
           else "projected" if any(o["projected"] for o in offers) else "offered")
    db.execute("INSERT OR IGNORE INTO rebuild_dialogue_type_feedback VALUES(?,?,?,?,?,?)",
               (request,owner,event,dt.VERSION,state,json.dumps(offers,separators=(",",":"))))
    # This is a bounded observation cache, never the underlying user ratings.
    db.execute("""DELETE FROM rebuild_dialogue_type_feedback WHERE owner=? AND turn IN
        (SELECT turn FROM rebuild_dialogue_type_feedback WHERE owner=? ORDER BY event DESC LIMIT -1 OFFSET ?)""",
        (owner,owner,WINDOW))

def grams(text):
    s=re.sub(r"\s+","",text.casefold())[:400]
    return Counter(["u:"+c for c in s]+["b:"+s[i:i+2] for i in range(len(s)-1)])

def cosine(a,b):
    denom=math.sqrt(sum(x*x for x in a.values())*sum(x*x for x in b.values()))
    return sum(x*b.get(k,0) for k,x in a.items())/denom if denom else 0.

def predict(query,examples):
    """Small supervised nearest-neighbour type predictor, abstaining on novelty.
    Examples are earlier DS user-message tags, never this turn's future tags.
    """
    q=grams(query)
    seen=set();near=[]
    for text,types in examples:
        if not types or text in seen:continue
        seen.add(text)
        similarity=cosine(q,grams(text))
        if similarity>=.35:near.append((similarity,text,types))
    near.sort(key=lambda x:-x[0])
    near=near[:5]
    if not near or (len(near)<2 and near[0][0]<.85):return {}
    counts=Counter()
    for sim,_,types in near:
        for label in types:counts[label]+=sim**3/len(types)
    total=sum(counts.values())
    return {k:v/total for k,v in counts.items()} if total else {}

def reward(db,owner,request,o):
    """Resolve current feedback lazily so edits/retractions take effect."""
    if ma_learning.fact_table(db):
        rows=db.execute("""SELECT * FROM rebuild_ma_fact_feedback WHERE owner=? AND request=? AND ref=?
            ORDER BY CASE source WHEN 'user' THEN 0 ELSE 1 END""",(owner,request,o["ref"])).fetchall()
        for row in rows:
            if row["source"]=="user" and ma_learning.valid(db,owner,row):
                return row["reward"]/2.
    if ma_learning.exists(db):
        row=db.execute("""SELECT * FROM rebuild_ma_rating WHERE owner=? AND cue_digest=? AND ref=?""",
            (owner,o["cue_digest"],o["ref"])).fetchone()
        if row and ma_learning.valid(db,owner,row):return float(row["rating"])
    if ma_learning.fact_table(db):
        for row in rows:
            if row["source"]=="teacher" and ma_learning.valid(db,owner,row):
                return .35*row["reward"]
    return 0.

def accumulate(samples):
    """Fractional multi-label mass; unknown/nonselection is not negative."""
    matrix=defaultdict(lambda:[0.,0.,0.,0.]) # positive,negative,projection,exposure
    for qtypes,stypes,r,projected in samples:
        if not qtypes or not stypes:continue
        mass=1/(len(qtypes)*len(stypes))
        for q in qtypes:
            for s in stypes:
                cell=matrix[q,s]
                cell[0]+=max(0.,r)*mass
                cell[1]+=max(0.,-r)*mass
                cell[2]+=float(projected and r>=0)*mass
                cell[3]+=mass
    return matrix

def bonus(distribution,source_types,matrix):
    if not distribution or not source_types:return 0.
    total=0.
    for q,p in distribution.items():
        for s in source_types:
            pos,neg,used,exposure=matrix.get((q,s),(0.,0.,0.,0.))
            # Signed outcome utility plus a strictly bounded weak usage signal.
            total+=p/len(source_types)*(.08*(pos-neg)/(3+pos+neg)+.02*used/(4+exposure))
    return max(-LIMIT,min(LIMIT,total))

def prepare(db,owner,query,rows,request,*,before,policy_mode):
    """Bounded historical training and local scoring, with no persisted raw text."""
    if policy_mode not in MODES:return None
    historical=db.execute("""SELECT t.id,t.prompt FROM rebuild_turns t
        JOIN rebuild_sessions s ON s.id=t.session
        JOIN rebuild_dialogue_types d ON d.turn=t.id AND d.role='user' AND d.version=?
        LEFT JOIN rebuild_session_options o ON o.session=s.id
        WHERE s.owner=? AND t.state='done' AND o.deleted_at IS NULL AND t.created<=? AND t.id<>?
        ORDER BY t.created DESC,t.event DESC LIMIT ?""",(dt.VERSION,owner,before,request,HISTORY)).fetchall()
    tags=dt.read(db,owner,[r["id"] for r in historical])
    dist=predict(query,[(r["prompt"],tags.get(r["id"]+":user",[])) for r in historical
                       if ma_learning.safe(r["prompt"])])
    report={"mode":policy_mode,"query_types":dist,"observations":0,"learned_pairs":0,"bonuses":{}}
    if not dist:return report
    samples=historical_samples(db,owner,request,before=before,rows=rows,tags=tags)
    matrix=accumulate(samples)
    report.update(observations=len(samples),learned_pairs=len(matrix),
        bonuses={r["id"]:bonus(dist,tags.get(r["id"],[]),matrix) for r in rows})
    return report


def historical_samples(db,owner,request,*,before,rows=(),tags=None):
    """Shared validated observation set for scoring and read-only projection."""
    if tags is None:tags={}
    receipts=db.execute("""SELECT f.turn,f.offers FROM rebuild_dialogue_type_feedback f
        JOIN rebuild_turns t ON t.id=f.turn JOIN rebuild_sessions s ON s.id=t.session
        LEFT JOIN rebuild_session_options o ON o.session=s.id
        WHERE f.owner=? AND s.owner=? AND f.version=? AND t.state='done'
        AND o.deleted_at IS NULL AND t.created<=? AND t.id<>?
        ORDER BY f.event DESC LIMIT ?""",(owner,owner,dt.VERSION,before,request,WINDOW)).fetchall()
    decoded=[(r["turn"],json.loads(r["offers"])) for r in receipts]
    ids=sorted({r["id"].rsplit(":",1)[0] for r in rows}|
               {turn for turn,_ in decoded}|{o["source_turn"] for _,offers in decoded for o in offers})
    for i in range(0,len(ids),512):tags.update(dt.read(db,owner,ids[i:i+512]))
    samples=[];seen=set()
    for turn,offers in decoded:
        qtypes=tags.get(turn+":user",[])
        if not qtypes:continue
        for o in offers:
            key=(o["cue_digest"],o["ref"])
            if key in seen:continue
            stypes=tags.get(o["ref"],[])
            if not stypes or not ma_learning.valid(db,owner,{"request":turn,**o}):continue
            seen.add(key)
            # Direct MA projection is not independent evidence of relevance.
            # Old receipts lacking a selector marker are neutral.
            samples.append((qtypes,stypes,reward(db,owner,turn,o),o.get("qwen_selected") is True))
    return samples


def graph_view(db,owner,*,request=None,current_only=True):
    """Read-only type layer for a star map, not a replay of neuronal activation.

    Global view uses the same bounded observations and signed bonuses as the
    learner. A turn view uses only history preceding that turn, and reports
    post-response labels separately. No message text, source IDs or digests
    are emitted; graph nodes are type labels, not extra MA token nodes.
    """
    if not isinstance(owner,str) or not owner:raise ValueError("owner required")
    before=float("inf")
    current={"user":[],"ai":[]}
    if request is not None:
        if not isinstance(request,str) or len(request)!=32:raise ValueError("invalid turn")
        row=db.execute("""SELECT t.created FROM rebuild_turns t
            JOIN rebuild_sessions s ON s.id=t.session
            LEFT JOIN rebuild_session_options o ON o.session=s.id
            WHERE t.id=? AND s.owner=? AND t.state='done' AND o.deleted_at IS NULL""",
            (request,owner)).fetchone()
        if row is None:raise KeyError("turn unavailable")
        before=row["created"]
        tags=dt.read(db,owner,[request])
        current={role:tags.get(request+":"+role,[]) for role in current}
    recent=db.execute("""SELECT t.id FROM rebuild_turns t
        JOIN rebuild_sessions s ON s.id=t.session
        LEFT JOIN rebuild_session_options o ON o.session=s.id
        WHERE s.owner=? AND t.state='done' AND o.deleted_at IS NULL
        AND t.created<=? AND t.id<>? ORDER BY t.created DESC,t.event DESC LIMIT ?""",
        (owner,before,request or "",HISTORY)).fetchall()
    tags=dt.read(db,owner,[r["id"] for r in recent if len(r["id"])==32])
    counts=Counter(label for labels in tags.values() for label in labels)
    samples=historical_samples(db,owner,request or "",before=before)
    matrix=accumulate(samples)
    edges=[]
    active=set(current["user"]+current["ai"])
    for (q,t),(pos,neg,used,exposure) in sorted(matrix.items()):
        if request is not None and current_only and q not in current["user"]:continue
        score=bonus({q:1.},[t],matrix)
        # Unknown and unselected observations alone do not create edges.
        if not score:continue
        active.update((q,t))
        edges.append({"source":"type:"+q,"target":"type:"+t,"weight":abs(score)/LIMIT,
                      "signed_bonus":score,"positive_mass":pos,"negative_mass":neg,
                      "qwen_mass":used,"exposure_mass":exposure,"directed":True})
    if request is None or not current_only:active.update(counts)
    nodes=[{"id":"type:"+label,"label":label,"kind":"dialogue_type",
            "count":counts[label],"current_user":label in current["user"],
            "current_ai":label in current["ai"]}
           for label in dt.TYPES if label in active]
    return {"schema":"synora.dialogue-type-graph.v1","scope":"turn" if request is not None else "global",
            "label_phase":"post_response","edge_semantics":"current_feedback_on_prior_observations",
            "window":WINDOW,"observations":len(samples),"nodes":nodes,"edges":edges}


def scoped_graph(db,owner,*,session=None,turn=None,single_turn=False):
    """Reuse the existing safe source window; no new memory or model calls."""
    from . import ma_concept_map as cm
    events,_,coverage=cm.collect_scoped(db,owner,session=session,turn=turn,single_turn=single_turn)
    ids=list(dict.fromkeys(e["id"].rsplit(":",1)[0] for e in events))
    tags=dt.read(db,owner,[ref for ref in ids if len(ref)==32])
    graph=graph_view(db,owner,request=turn if turn else None,current_only=single_turn)
    if session is not None and not single_turn:
        # Session labels/words are session-local. Learned edges may reflect
        # older account-wide feedback; do not present them as session events.
        local=Counter(t for e in events for t in tags.get(e["id"],[]))
        user_types={t for e in events if e["id"].endswith(":user") for t in tags.get(e["id"],[])}
        graph["edges"]=[e for e in graph["edges"] if e["source"][5:] in user_types]
        graph["nodes"]=[dict(id="type:"+t,label=t,kind="dialogue_type",count=local[t],
            current_user=False,current_ai=False) for t in dt.TYPES
            if local[t] or any("type:"+t in (e["source"],e["target"]) for e in graph["edges"])]
        graph["scope"]="current"
    if session is None:
        # The lexical view uses balanced cross-session source sampling, which
        # differs from the learner's strictly recent window.
        existing={n["id"] for n in graph["nodes"]}
        local=Counter(t for labels in tags.values() for t in labels)
        graph["nodes"].extend(dict(id="type:"+t,label=t,kind="dialogue_type",
            count=local[t],current_user=False,current_ai=False) for t in dt.TYPES
            if local[t] and "type:"+t not in existing)
    graph["coverage"]=coverage
    return graph,events,tags


def lexical_overlay(graph,events,tags):
    """Display observed type/word cooccurrence, never learned utility."""
    from . import ma_concept_map as cm
    counts=Counter()
    denominators=Counter()
    words_by_type=defaultdict(Counter)
    for event in events:
        labels=tags.get(event["id"],[])
        if not labels:continue
        words=cm.concepts(event["text"])
        for label in labels:
            if label not in dt.TYPES:continue
            denominators[label]+=1
            words_by_type[label].update(words)
        counts.update(words)
    nodes={n["id"]:{**n,"weight":max(1,n["count"])} for n in graph["nodes"]}
    edges=[{**e,"kind":"type_feedback","raw_weight":e["signed_bonus"]} for e in graph["edges"]]
    for label,words in words_by_type.items():
        key="type:"+label
        if key not in nodes:continue
        for word,count in sorted(words.items(),key=lambda v:(-v[1],v[0]))[:5]:
            wid="word:"+cm._id(word)
            nodes[wid]={"id":wid,"label":word,"kind":"type_word","weight":counts[word]}
            edges.append({"source":key,"target":wid,"kind":"type_word_observation",
                "weight":count/denominators[label],"source_count":count,"directed":False})
    return {**graph,"mode":"dialogue_type","status":"ready" if nodes else "empty",
            "nodes":list(nodes.values()),"edges":edges,"total_nodes":len(nodes),
            "activation_status":"not_recorded","activation":[]}

"""ACE stage 1: versioned shadow learning and capability/route registry.

A small trainable softmax classifier over hashed character n-grams. It predicts,
never authorizes or executes actions. A label is a teacher recommendation, not
proof of a better counterfactual route. No raw conversation copy or pickle.
"""
from __future__ import annotations
import hashlib
import json
import math
import time
from collections import Counter
from synora.store import Conflict
from . import aco_semantic, shared_policy, cognitive_prompts as cp

DIM=1024
CAPABILITIES={"dialogue":"交流模型","cognition":"认知模型","memory_search":"本地只读记忆检索","tool":"已授权工具"}
ROUTES={"A":{"name":"直接交流","steps":["dialogue"]},
        "B":{"name":"前置认知","steps":["cognition","dialogue"]},
        "C":{"name":"后置判决","steps":["dialogue","cognition","dialogue?"]}}
MAX_SAMPLES=400
INCREMENT_RATE=.01
PREFER_B_MARGIN=.10
TEACHING_CONTEXT_LIMIT=32000
LEGACY_REVIEW_WINDOW=6
REVIEW_WINDOW=12

def init(store):
    from . import ace_memory_tasks
    ace_memory_tasks.init(store)
    shared_policy.init(store)
    with store.transaction() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS rebuild_ace_routes(
            owner TEXT NOT NULL,name TEXT NOT NULL,revision INTEGER NOT NULL,
            definition TEXT NOT NULL,PRIMARY KEY(owner,name,revision))""")
        db.execute("""CREATE TABLE IF NOT EXISTS rebuild_ace_labels(
            owner TEXT NOT NULL,turn TEXT NOT NULL,revision INTEGER NOT NULL,
            route TEXT,route_revision INTEGER,origin TEXT NOT NULL,teacher_event INTEGER,created REAL NOT NULL,
            PRIMARY KEY(owner,turn,revision))""")
        db.execute("""CREATE TABLE IF NOT EXISTS rebuild_ace_models(
            owner TEXT NOT NULL,version INTEGER NOT NULL,parameters TEXT NOT NULL,
            metrics TEXT NOT NULL,created REAL NOT NULL,PRIMARY KEY(owner,version))""")
        db.execute("""CREATE TABLE IF NOT EXISTS rebuild_ace_advice(
            owner TEXT NOT NULL,event INTEGER NOT NULL,provider TEXT NOT NULL,slot TEXT NOT NULL,
            route TEXT,route_revision INTEGER,status TEXT NOT NULL,created REAL NOT NULL,
            PRIMARY KEY(owner,event,provider,slot))""")
        db.execute("""CREATE TABLE IF NOT EXISTS rebuild_ace_settings(
            owner TEXT PRIMARY KEY,mode TEXT NOT NULL,forced TEXT,auto_train INTEGER NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS rebuild_ace_training_attempt(
            owner TEXT PRIMARY KEY,signature TEXT NOT NULL,source_count INTEGER NOT NULL,created REAL NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS rebuild_ace_dispatch(
            owner TEXT NOT NULL,turn TEXT NOT NULL,decision TEXT NOT NULL,
            PRIMARY KEY(owner,turn))""")
        db.execute("""CREATE TABLE IF NOT EXISTS rebuild_ace_active(
            owner TEXT PRIMARY KEY,version INTEGER NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS rebuild_ace_predictions(
            owner TEXT NOT NULL,turn TEXT NOT NULL,version INTEGER,
            scores TEXT NOT NULL,created REAL NOT NULL,PRIMARY KEY(owner,turn))""")

def routes(db,owner):
    owner=shared_policy.owner(db,owner)
    result={k:{**v,"revision":0} for k,v in ROUTES.items()}
    for r in db.execute("""SELECT r.* FROM rebuild_ace_routes r WHERE owner=?
        AND revision=(SELECT max(x.revision) FROM rebuild_ace_routes x
                      WHERE x.owner=r.owner AND x.name=r.name)""",(owner,)):
        result[r["name"]]={**json.loads(r["definition"]),"revision":r["revision"]}
    return result

def save_route(store,owner,key,name,steps,revision):
    if not isinstance(key,str) or not 1<=len(key)<=24 or not key.isascii() or not key.replace("_","").isalnum():
        raise ValueError("invalid route id")
    if not isinstance(name,str) or not 1<=len(name.strip())<=80 or not isinstance(steps,list) or not 1<=len(steps)<=8:
        raise ValueError("invalid route")
    if any(not isinstance(s,str) or s.rstrip("?") not in CAPABILITIES or s not in (s.rstrip("?"),s.rstrip("?")+"?") for s in steps):
        raise ValueError("unknown capability")
    with store.transaction() as db:
        owner=shared_policy.owner(db,owner)
        old=routes(db,owner).get(key)
        current=old["revision"] if old else 0
        if type(revision) is not int or revision!=current: raise Conflict("stale route")
        if not old and len(routes(db,owner))>=32: raise ValueError("route limit")
        definition={"name":name.strip(),"steps":steps}
        db.execute("INSERT INTO rebuild_ace_routes VALUES(?,?,?,?)",(owner,key,current+1,json.dumps(definition,ensure_ascii=False)))
        return {**definition,"revision":current+1}

def features(text):
    # Stable feature mapping, bounded work, no keyword routing or vocabulary file.
    s=" ".join(text.casefold().split())[:1600]
    c=Counter()
    for n in (1,2,3):
        for i in range(len(s)-n+1):
            h=hashlib.blake2s(s[i:i+n].encode(),digest_size=4).digest()
            c[int.from_bytes(h,"big")%DIM]+=1
    norm=math.sqrt(sum(v*v for v in c.values())) or 1
    return {k:v/norm for k,v in c.items()}

def scores(weights,x):
    if not weights: return {}
    raw={k:sum(w[i]*v for i,v in x.items())+w[-1] for k,w in weights.items()}
    peak=max(raw.values())
    p={k:math.exp(v-peak) for k,v in raw.items()}
    total=sum(p.values())
    return {k:v/total for k,v in p.items()}

def fit(samples,labels,epochs=8,*,dimension=DIM):
    weights={k:[0.0]*(dimension+1) for k in labels}
    if not weights: return weights
    for _ in range(epochs):
        for x,y in samples:
            p=scores(weights,x)
            for k,w in weights.items():
                delta=.15*((1 if k==y else 0)-p[k])
                for i,v in x.items(): w[i]+=delta*v
                w[-1]+=delta
    return weights

def _source(db,owner,turn):
    return db.execute("""SELECT t.id,t.prompt,t.event,t.state FROM rebuild_turns t
        JOIN rebuild_sessions s ON s.id=t.session LEFT JOIN rebuild_session_options o ON o.session=s.id
        WHERE t.id=? AND s.owner=? AND o.deleted_at IS NULL AND t.state='done'""",(turn,owner)).fetchone()

def review_window_size(payload):
    # Historical receipts lack the new width marker. Keep their original
    # six-turn reconstruction even after a release or delayed recovery.
    return REVIEW_WINDOW if payload.get("ma_review_window")==REVIEW_WINDOW else LEGACY_REVIEW_WINDOW


def review_due(db,owner,session):
    # Count completed joint dialogue rounds since the last recorded boundary,
    # including old six-turn boundaries. Tool-only/non-joint turns do not
    # consume the new review quota. A pending/unconfirmed provider attempt is
    # never retried just because the interval changed.
    count=db.execute("""SELECT count(*) FROM rebuild_turns t
        JOIN events e ON e.seq=t.event JOIN rebuild_sessions s ON s.id=t.session
        WHERE s.owner=? AND t.session=? AND t.state='done'
        AND json_extract(e.payload,'$.ma_joint_context')=1
        AND t.event>COALESCE((SELECT max(b.event) FROM rebuild_turns b
            JOIN events be ON be.seq=b.event
            WHERE b.session=t.session AND b.state='done'
            AND json_extract(be.payload,'$.ma_review_due')=1),0)""",
        (owner,session)).fetchone()[0]
    return count+1>=REVIEW_WINDOW


def teaching_window(db,owner,session,event,selector):
    anchor=db.execute("SELECT payload FROM events WHERE seq=? AND actor=?",(event,owner)).fetchone()
    width=review_window_size(json.loads(anchor["payload"])) if anchor else LEGACY_REVIEW_WINDOW
    # New batches count joint dialogue only. Legacy receipts retain their
    # original selection and numbering, including any tool-only rows.
    rows=db.execute("""SELECT t.id,t.event,t.prompt,t.answer,e.payload FROM rebuild_turns t
        JOIN rebuild_sessions s ON s.id=t.session JOIN events e ON e.seq=t.event
        LEFT JOIN rebuild_session_options o ON o.session=s.id WHERE s.owner=? AND t.session=? AND o.deleted_at IS NULL
        AND t.state='done' AND t.event<=?
        AND (?=6 OR json_extract(e.payload,'$.ma_joint_context')=1)
        ORDER BY t.event DESC LIMIT ?""",
        (owner,session,event,width,width)).fetchall()
    pool={}; total=0; result=[]
    for i,r in enumerate(rows):
        payload=json.loads(r["payload"]); view=payload.get("layer_view",{})
        ids=view.get("history_turns"); layers=view.get("layers",{})
        complete=isinstance(ids,list) and "base_cognition_snapshot" in payload and all(k in layers for k in ("L0","L1"))
        complete=complete and len(r["prompt"])<=1600 and len(r["answer"])<=800
        row={"ref":str(len(rows)-i),"turn":r["id"],"user":r["prompt"][:1600],"assistant":r["answer"][:800],
             "visible_context":{"complete":False}}
        dispatch=db.execute("SELECT decision FROM rebuild_ace_dispatch WHERE owner=? AND turn=?",(owner,r["id"])).fetchone()
        decision=json.loads(dispatch[0]) if dispatch else {}
        supplemental=decision.get("ma_projection")
        recovery=db.execute("""SELECT json_extract(payload,'$.result') FROM events
            WHERE actor=? AND topic='rebuild.ace.recovery' AND json_extract(payload,'$.chat_event')=?
            ORDER BY seq DESC LIMIT 1""",(owner,r["event"])).fetchone()
        if recovery and recovery[0] in ("returned","partial","empty","unavailable","unknown"):
            row["recovery"]={"route":decision.get("route","A"),"result":recovery[0]}
        if supplemental:
            from . import ma_advisor
            body=ma_advisor._source(db,owner,supplemental["turn"],supplemental["role"])
            if body is None or ma_advisor._digest(body)!=supplemental["digest"]:
                complete=False
            else:
                row["supplemental_evidence"]={"ref":supplemental["ref"],"role":supplemental["role"],"quote":body[:360]}
        if complete:
            added={}
            keys=[]
            for tid in ids:
                key="h:"+tid
                if key not in pool and key not in added:
                    h=db.execute("SELECT prompt,answer FROM rebuild_turns WHERE id=? AND session=? AND state='done'",(tid,session)).fetchone()
                    if h is None:
                        complete=False;break
                    added[key]={"user":h["prompt"],"assistant":h["answer"]}
                keys.append(key)
            if complete:
                background={"base":payload["base_cognition_snapshot"],
                    "L0":layers["L0"]["body"],"L1":layers["L1"]["body"],
                    "long_term":view.get("long_term",[]),
                    "selected":cp.recognition_view(payload.get("selected_context_snapshot")),
                    "manual":payload.get("manual_context_snapshot",{}),
                    "quote":cp.quote_view(payload.get("quote"))}
                encoded=json.dumps(background,ensure_ascii=False,sort_keys=True,separators=(",",":"))
                bk="b:"+hashlib.sha256(encoded.encode()).hexdigest()[:24]
                if bk not in pool: added[bk]=background
                cost=sum(len(k)+len(json.dumps(v,ensure_ascii=False,separators=(",",":")))+8 for k,v in added.items())+sum(len(k)+3 for k in keys)
                if total+cost<=TEACHING_CONTEXT_LIMIT:
                    total+=cost;pool.update(added)
                    row["visible_context"]={"complete":True,"history_refs":keys,"background_ref":bk,
                        "history_scope":view.get("history_scope")}
        result.append(row)
    result.reverse()
    if result: result[-1]["_context_pool"]=pool
    return result

def teach(db,owner,event,window,proposals,route_snapshot):
    if not isinstance(proposals,list) or len(proposals)>(REVIEW_WINDOW if len(window)>LEGACY_REVIEW_WINDOW else LEGACY_REVIEW_WINDOW): return
    refs={r["ref"]:r["turn"] for r in window if r.get("visible_context",{}).get("complete") is True}
    known=routes(db,owner)
    for p in proposals:
        if not isinstance(p,dict) or set(p)!={"ref","route"} or not isinstance(p["ref"],str) or not isinstance(p["route"],str): continue
        turn=refs.get(p["ref"]); route=p["route"]
        if turn is None or route not in known or known[route]!=route_snapshot.get(route) or not _source(db,owner,turn) or _web_override(db,owner,turn): continue
        # Never replace an existing teacher or human label on a repeat.
        db.execute("INSERT OR IGNORE INTO rebuild_ace_labels VALUES(?,?,1,?,?,?,?,?)",
                   (owner,turn,route,known[route]["revision"],"teacher_context",event,time.time()))

def correct(store,owner,turn,route,revision):
    with store.transaction() as db:
        if not _source(db,owner,turn): raise KeyError("source turn unavailable")
        if route is not None and (not isinstance(route,str) or route not in routes(db,owner)): raise ValueError("unknown route")
        old=db.execute("SELECT max(revision) FROM rebuild_ace_labels WHERE owner=? AND turn=?",(owner,turn)).fetchone()[0] or 0
        if type(revision) is not int or revision!=old: raise Conflict("stale label")
        db.execute("INSERT INTO rebuild_ace_labels VALUES(?,?,?,?,?,?,?,?)",(owner,turn,old+1,route,routes(db,owner)[route]["revision"] if route is not None else None,"human",None,time.time()))
        return {"turn":turn,"route":route,"revision":old+1}

def _labels(db,owner,*,training=False):
    # Keep private samples and their source receipts in their original accounts.
    # Only the server's local training/evaluation code can use the pooled rows.
    shared=shared_policy.configured(db)
    scope=None if training and shared is not None and owner==shared else owner
    return db.execute("""SELECT l.*,t.prompt,t.event FROM rebuild_ace_labels l
        JOIN rebuild_turns t ON t.id=l.turn JOIN rebuild_sessions s ON s.id=t.session
        LEFT JOIN rebuild_session_options o ON o.session=s.id WHERE l.owner=s.owner AND (? IS NULL OR l.owner=?)
        AND o.deleted_at IS NULL AND t.state='done'
        AND l.revision=(SELECT max(x.revision) FROM rebuild_ace_labels x WHERE x.owner=l.owner AND x.turn=l.turn)
        ORDER BY t.event DESC LIMIT ?""",(scope,scope,MAX_SAMPLES)).fetchall()

def _increment(store,owner,automatic):
    # A selected valid model is the base. Never rebuild it from zero on auto updates.
    with store.transaction() as db:
        owner=shared_policy.owner(db,owner)
        active=db.execute("""SELECT m.version,m.parameters,m.metrics FROM rebuild_ace_models m
            JOIN rebuild_ace_active a ON a.owner=m.owner AND a.version=m.version WHERE m.owner=?""",(owner,)).fetchone()
        if active is None: return None
        selected=active["version"]
        if automatic and not settings(db,owner)["auto_train"]:
            return {"version":selected,"adopted":False,"updates":0}
        prior=json.loads(active["metrics"])
        # Corrected evidence can invalidate a child; recover its nearest valid
        # retained ancestor instead of resetting learned weights.
        while not _valid_model(db,owner,prior):
            parent=prior.get("parent_version")
            if type(parent) is not int or not 0<parent<active["version"]:
                return {"version":selected,"adopted":False,"updates":0} if automatic else None
            active=db.execute("SELECT version,parameters,metrics FROM rebuild_ace_models WHERE owner=? AND version=?",(owner,parent)).fetchone()
            if active is None:
                return {"version":selected,"adopted":False,"updates":0} if automatic else None
            prior=json.loads(active["metrics"])
        current=routes(db,owner)
        sources=[list(x) for x in prior["sources"]]
        seen={tuple(x) for x in sources+prior.get("evaluated_sources",[])+prior.get("seen_sources",[])}
        rows=[r for r in reversed(_labels(db,owner,training=True)) if r["origin"] in ("human","teacher_context")
              and r["route"] in current and r["route_revision"]==current[r["route"]]["revision"]
              and route_kind(current[r["route"]]["steps"]) and (r["turn"],r["revision"]) not in seen]
        if not rows:
            if selected!=active["version"]:
                db.execute("UPDATE rebuild_ace_active SET version=? WHERE owner=?",(active["version"],owner))
            return {"version":active["version"],"adopted":selected!=active["version"],"updates":0}
        weights=json.loads(active["parameters"])
        feature_id=prior.get("feature_id",FEATURE_ID)
        dimension=policy_dimension(feature_id)
        for r in rows:
            if r["route"] not in weights: weights[r["route"]]=[0.0]*(dimension+1)
            x=policy_features(r["prompt"],feature_id); p=scores(weights,x)
            for k,w in weights.items():
                delta=INCREMENT_RATE*((1 if k==r["route"] else 0)-p[k])
                for i,v in x.items(): w[i]+=delta*v
                w[-1]+=delta
            sources.append([r["turn"],r["revision"]])
        generation=db.execute("SELECT max(version) FROM rebuild_ace_models WHERE owner=?",(owner,)).fetchone()[0] or 0
        metrics={"origin":"incremental","parent_version":active["version"],"updates":len(rows),"learning_rate":INCREMENT_RATE,
            "feature_id":feature_id,"dimension":dimension,
            "samples":len(sources),"train":len(sources),"distinct_inputs":len({r["prompt"] for r in rows}),
            "holdout":0,"holdout_classes":0,"baseline":0.0,"agreement":0.0,"human":sum(r["origin"]=="human" for r in rows),
            "mode":"shadow","route_revisions":{k:current[k]["revision"] for k in weights},"sources":sources,
            "evaluated_sources":[],"seen_sources":[list(x) for x in sorted(seen-set(map(tuple,sources)))]}
        db.execute("INSERT INTO rebuild_ace_models VALUES(?,?,?,?,?)",(owner,generation+1,json.dumps(weights),json.dumps(metrics),time.time()))
        db.execute("UPDATE rebuild_ace_active SET version=? WHERE owner=?",(generation+1,owner))
        return {"version":generation+1,"adopted":True,**{k:v for k,v in metrics.items() if k not in ("sources","evaluated_sources","seen_sources")}}

def train(store,owner,*,automatic=False):
    incremental=_increment(store,owner,automatic)
    if incremental is not None: return incremental
    with store.transaction(write=False) as db:
        owner=shared_policy.owner(db,owner)
        labels=routes(db,owner)
        rows=[dict(r) for r in reversed(_labels(db,owner,training=True)) if r["route"] in labels and r["route_revision"]==labels[r["route"]]["revision"]]
        generation=db.execute("SELECT max(version) FROM rebuild_ace_models WHERE owner=?",(owner,)).fetchone()[0] or 0
    if len(rows)<12 or len({r["route"] for r in rows})<2:
        raise ValueError("need at least 12 labeled samples and two routes")
    # Chronological holdout; evaluation measures agreement, not real dialogue quality.
    cut=max(1,int(len(rows)*.8))
    samples=[(features(r["prompt"]),r["route"]) for r in rows]
    trained_labels=sorted({y for _,y in samples[:cut]})
    if len(trained_labels)<2: raise ValueError("training split requires two routes")
    weights=fit(samples[:cut],trained_labels)
    guesses=[(scores(weights,x),y) for x,y in samples[cut:]]
    correct_count=sum(max(p,key=p.get)==y for p,y in guesses)
    holdout_labels=Counter(y for _,y in samples[cut:])
    metrics={"samples":len(rows),"distinct_inputs":len({r["prompt"] for r in rows}),"holdout_classes":len(holdout_labels),"baseline":max(holdout_labels.values())/(len(rows)-cut),"train":cut,"holdout":len(rows)-cut,"agreement":correct_count/(len(rows)-cut),
             "human":sum(r["origin"]=="human" for r in rows),"mode":"shadow","route_revisions":{k:labels[k]["revision"] for k in trained_labels},"sources":[[r["turn"],r["revision"]] for r in rows[:cut]],"evaluated_sources":[[r["turn"],r["revision"]] for r in rows[cut:]]}
    with store.transaction() as db:
        latest=db.execute("SELECT max(version) FROM rebuild_ace_models WHERE owner=?",(owner,)).fetchone()[0] or 0
        if latest!=generation: raise Conflict("training version changed")
        # Reject if data/route definitions changed while training.
        if routes(db,owner)!=labels or [(r["turn"],r["revision"]) for r in reversed(_labels(db,owner,training=True)) if r["route"] in labels and r["route_revision"]==labels[r["route"]]["revision"]]!=[(r["turn"],r["revision"]) for r in rows]:
            raise Conflict("training data changed")
        db.execute("INSERT INTO rebuild_ace_models VALUES(?,?,?,?,?)",(owner,generation+1,json.dumps(weights),json.dumps(metrics),time.time()))
        old=db.execute("""SELECT m.metrics FROM rebuild_ace_models m JOIN rebuild_ace_active a
            ON a.owner=m.owner AND a.version=m.version WHERE m.owner=?""",(owner,)).fetchone()
        prior=json.loads(old["metrics"]) if old else None
        # Automatic training may preserve the current candidate rather than replace
        # it with a weaker label-agreement result. Scores are not quality proof.
        adopted=not automatic or not prior or not _valid_model(db,owner,prior) or metrics["agreement"]>=prior["agreement"]
        if adopted:
            db.execute("INSERT INTO rebuild_ace_active VALUES(?,?) ON CONFLICT(owner) DO UPDATE SET version=excluded.version",(owner,generation+1))
    return {"version":generation+1,"adopted":adopted,**{k:v for k,v in metrics.items() if k not in ("sources","evaluated_sources","seen_sources")}}

FEATURE_ID="blake2s32-be-char-1-3-casefold-whitespace-1600-l2-v1"

def policy_dimension(feature_id):
    if feature_id==FEATURE_ID: return DIM
    if feature_id==aco_semantic.FEATURE_ID: return aco_semantic.DIM
    raise ValueError("unknown policy feature family")

def policy_features(text,feature_id):
    if feature_id==FEATURE_ID: return features(text)
    if feature_id==aco_semantic.FEATURE_ID: return aco_semantic.features(text)
    raise ValueError("unknown policy feature family")

def import_policy(store,owner,package):
    """Import data only; external evaluation is descriptive, never local evidence."""
    if not isinstance(package,dict) or package.get("schema")!="synora.aco.policy.v1":
        raise ValueError("incompatible policy format")
    feature_id=package.get("feature_id")
    dimension=policy_dimension(feature_id)
    if package.get("dimension")!=dimension: raise ValueError("incompatible policy dimension")
    weights=package.get("parameters")
    definitions=package.get("routes")
    if not isinstance(weights,dict) or not 2<=len(weights)<=32 or not isinstance(definitions,dict) or set(weights)!=set(definitions):
        raise ValueError("invalid policy routes")
    for w in weights.values():
        if not isinstance(w,list) or len(w)!=dimension+1 or any(type(v) not in (int,float) or abs(v)>1e6 or not math.isfinite(v) for v in w):
            raise ValueError("invalid weights")
    external=package.get("metrics",{})
    if not isinstance(external,dict): raise ValueError("invalid metrics")
    reported={}
    for k in ("samples","holdout","agreement"):
        if k not in external: continue
        v=external[k]
        if k=="agreement":
            if type(v) not in (int,float) or not 0<=v<=1: raise ValueError("invalid reported agreement")
        elif type(v) is not int or not 0<=v<=1000000000: raise ValueError("invalid reported count")
        reported[k]=v
    with store.transaction() as db:
        owner=shared_policy.owner(db,owner)
        current=routes(db,owner)
        for k,definition in definitions.items():
            if k not in current or not isinstance(definition,dict) or type(definition.get("revision")) is not int or definition["revision"]!=current[k]["revision"] or definition.get("steps")!=current[k]["steps"]:
                raise ValueError("incompatible route definition")
        metrics={"samples":0,"distinct_inputs":0,"holdout":0,"holdout_classes":0,"baseline":1.0,"agreement":0.0,"train":0,"human":0,"mode":"shadow",
                 "route_revisions":{k:current[k]["revision"] for k in weights},"sources":[],"evaluated_sources":[],
                 "origin":"offline_import","reported_metrics":reported,"feature_id":feature_id,"dimension":dimension,
                 "package_sha256":hashlib.sha256(json.dumps({"parameters":weights,"routes":definitions,"feature_id":feature_id},sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()}
        generation=db.execute("SELECT max(version) FROM rebuild_ace_models WHERE owner=?",(owner,)).fetchone()[0] or 0
        db.execute("INSERT INTO rebuild_ace_models VALUES(?,?,?,?,?)",(owner,generation+1,json.dumps(weights,allow_nan=False),json.dumps(metrics),time.time()))
    return {"version":generation+1,"origin":"offline_import","adopted":False,"reported_metrics":reported}

def evaluate_import(store,owner,version):
    """Evaluate the selected imported model on existing local labeled turns.
    This is label agreement, not a measurement of response quality.
    """
    if type(version) is not int or version<1: raise ValueError("invalid version")
    with store.transaction() as db:
        owner=shared_policy.owner(db,owner)
        row=db.execute("SELECT parameters,metrics FROM rebuild_ace_models WHERE owner=? AND version=?",(owner,version)).fetchone()
        if row is None: raise KeyError("unknown model")
        metrics=json.loads(row["metrics"])
        if metrics.get("deleted_at") is not None: raise KeyError("unknown model")
        if metrics.get("origin")!="offline_import": raise ValueError("not an imported version")
        current=routes(db,owner)
        if not all(k in current and current[k]["revision"]==v for k,v in metrics["route_revisions"].items()):
            raise Conflict("route changed")
        weights=json.loads(row["parameters"])
        rows=[r for r in reversed(_labels(db,owner,training=True)) if r["route"] in current and r["route_revision"]==current[r["route"]]["revision"]]
        if not rows: raise ValueError("no local labels")
        counts=Counter(r["route"] for r in rows)
        agreement=sum(max(p,key=p.get)==r["route"] for r in rows for p in [scores(weights,policy_features(r["prompt"],metrics.get("feature_id",FEATURE_ID)))])/len(rows)
        metrics.update(samples=len(rows),distinct_inputs=len({r["prompt"] for r in rows}),holdout=len(rows),
                       holdout_classes=len(counts),baseline=max(counts.values())/len(rows),agreement=agreement,
                       human=sum(r["origin"]=="human" for r in rows),evaluated_sources=[[r["turn"],r["revision"]] for r in rows])
        db.execute("UPDATE rebuild_ace_models SET metrics=? WHERE owner=? AND version=?",(json.dumps(metrics),owner,version))
    return {"version":version,"samples":len(rows),"agreement":agreement}

def _valid_model(db,owner,metrics):
    if metrics.get("deleted_at") is not None:
        return False
    current=routes(db,owner)
    if not all(k in current and current[k]["revision"]==v for k,v in metrics["route_revisions"].items()):
        return False
    # Corrected or deleted training evidence invalidates the shadow candidate.
    # New samples alone do not invalidate existing parameters.
    for tid,revision in metrics["sources"]+metrics.get("evaluated_sources",[]):
        source_owner=owner
        if shared_policy.configured(db)==owner:
            row=db.execute("SELECT s.owner FROM rebuild_turns t JOIN rebuild_sessions s ON s.id=t.session WHERE t.id=?",(tid,)).fetchone()
            if row is None: return False
            source_owner=row["owner"]
        if not _source(db,source_owner,tid): return False
        latest=db.execute("SELECT max(revision) FROM rebuild_ace_labels WHERE owner=? AND turn=?",(source_owner,tid)).fetchone()[0]
        if latest!=revision: return False
    return True

def activate(store,owner,version):
    if type(version) is not int or version<1: raise ValueError("invalid version")
    with store.transaction() as db:
        owner=shared_policy.owner(db,owner)
        row=db.execute("SELECT metrics FROM rebuild_ace_models WHERE owner=? AND version=?",(owner,version)).fetchone()
        if row is None: raise KeyError("unknown model")
        metrics=json.loads(row["metrics"])
        if metrics.get("deleted_at") is not None: raise KeyError("unknown model")
        if not _valid_model(db,owner,metrics): raise Conflict("training evidence changed")
        if metrics.get("feature_id",FEATURE_ID)==aco_semantic.FEATURE_ID:
            policy_features("你好",aco_semantic.FEATURE_ID)
        db.execute("INSERT INTO rebuild_ace_active VALUES(?,?) ON CONFLICT(owner) DO UPDATE SET version=excluded.version",(owner,version))
    return {"version":version,"mode":"shadow"}

def deactivate(store,owner,version):
    if type(version) is not int or version<1: raise ValueError("invalid version")
    with store.transaction() as db:
        owner=shared_policy.owner(db,owner)
        current=db.execute("SELECT version FROM rebuild_ace_active WHERE owner=?",(owner,)).fetchone()
        if current is not None and current["version"]!=version:
            raise Conflict("active version changed")
        if current is not None:
            db.execute("DELETE FROM rebuild_ace_active WHERE owner=? AND version=?",(owner,version))
    return {"version":version,"active_version":None}

def delete_model(store,owner,version):
    """Remove parameters, retaining a tombstone so historical version IDs never get reused."""
    if type(version) is not int or version<1: raise ValueError("invalid version")
    with store.transaction() as db:
        owner=shared_policy.owner(db,owner)
        row=db.execute("SELECT metrics FROM rebuild_ace_models WHERE owner=? AND version=?",(owner,version)).fetchone()
        if row is None: raise KeyError("unknown model")
        metrics=json.loads(row["metrics"])
        if metrics.get("deleted_at") is not None:
            return {"version":version,"deleted":True}
        current=db.execute("SELECT version FROM rebuild_ace_active WHERE owner=?",(owner,)).fetchone()
        if current is not None and current["version"]==version:
            raise Conflict("deactivate model before deleting")
        # Erase the parameter payload, not chat labels, receipts or historical predictions.
        tombstone={"deleted_at":time.time(),"origin":metrics.get("origin","server_training")}
        db.execute("UPDATE rebuild_ace_models SET parameters=?,metrics=? WHERE owner=? AND version=?",
                   ("{}",json.dumps(tombstone),owner,version))
    return {"version":version,"deleted":True}

def predict(db,owner,turn,prompt):
    actor=owner
    owner=shared_policy.owner(db,owner)
    row=db.execute("""SELECT m.version,m.parameters,m.metrics FROM rebuild_ace_models m
        JOIN rebuild_ace_active a ON a.owner=m.owner AND a.version=m.version WHERE m.owner=?""",(owner,)).fetchone()
    valid=row and _valid_model(db,owner,json.loads(row["metrics"]))
    metrics=json.loads(row["metrics"]) if valid else {}
    try:
        p=scores(json.loads(row["parameters"]),policy_features(prompt,metrics.get("feature_id",FEATURE_ID))) if valid else {}
    except Exception:
        # A broken optional encoder never takes down dialogue; use the most
        # recent retained compatible hashed policy if available.
        p={};valid=False
        for backup in db.execute("SELECT version,parameters,metrics FROM rebuild_ace_models WHERE owner=? ORDER BY version DESC",(owner,)):
            m=json.loads(backup["metrics"])
            if m.get("feature_id",FEATURE_ID)!=FEATURE_ID or not _valid_model(db,owner,m): continue
            row=backup;metrics=m;valid=True;p=scores(json.loads(row["parameters"]),features(prompt));break
    db.execute("INSERT OR IGNORE INTO rebuild_ace_predictions VALUES(?,?,?,?,?)",(actor,turn,row["version"] if valid else None,json.dumps(p),time.time()))
    return {"version":row["version"] if valid else None,"scores":p,"metrics":json.loads(row["metrics"]) if valid else {}}

def view(store,owner):
    with store.transaction(write=False) as db:
        labels=_labels(db,owner)
        policy=shared_policy.owner(db,owner)
        training_labels=_labels(db,policy,training=True)
        versions=[{"version":r["version"],**{k:v for k,v in json.loads(r["metrics"]).items() if k not in ("sources","evaluated_sources","seen_sources")},"created":r["created"]} for r in db.execute(
            "SELECT version,metrics,created FROM rebuild_ace_models WHERE owner=? AND json_extract(metrics,'$.deleted_at') IS NULL ORDER BY version DESC LIMIT 30",(policy,))]
        # All actual cognitive receipts, including failures, as observations rather than invented labels.
        calls=[dict(r) for r in db.execute("""SELECT c.slot,c.status,count(*) AS count
            FROM model_calls c JOIN rebuild_turns t ON t.event=c.event_seq JOIN rebuild_sessions s ON s.id=t.session
            LEFT JOIN rebuild_session_options o ON o.session=s.id WHERE s.owner=? AND o.deleted_at IS NULL
            AND (c.slot LIKE 'rebuild-cognition-%' OR c.slot='rebuild-feedback') GROUP BY c.slot,c.status""",(owner,))]
        predictions=[{"turn":r["turn"],"version":r["version"],"scores":json.loads(r["scores"])} for r in db.execute(
            """SELECT p.* FROM rebuild_ace_predictions p JOIN rebuild_turns t ON t.id=p.turn
            JOIN rebuild_sessions s ON s.id=t.session LEFT JOIN rebuild_session_options o ON o.session=s.id
            WHERE p.owner=? AND s.owner=? AND o.deleted_at IS NULL ORDER BY p.created DESC LIMIT 20""",(owner,owner))]
        active=db.execute("SELECT version FROM rebuild_ace_active WHERE owner=?",(policy,)).fetchone()
        advice=[dict(r) for r in db.execute("""SELECT a.slot,a.status,a.route,count(*) AS count FROM rebuild_ace_advice a
            JOIN rebuild_turns t ON t.event=a.event JOIN rebuild_sessions s ON s.id=t.session
            LEFT JOIN rebuild_session_options o ON o.session=s.id WHERE a.owner=? AND s.owner=? AND o.deleted_at IS NULL
            GROUP BY a.slot,a.status,a.route""",(owner,owner))]
        dispatches={r["turn"]:json.loads(r["decision"]) for r in db.execute("""SELECT d.* FROM rebuild_ace_dispatch d
            JOIN rebuild_turns t ON t.id=d.turn JOIN rebuild_sessions s ON s.id=t.session
            LEFT JOIN rebuild_session_options o ON o.session=s.id WHERE d.owner=? AND s.owner=? AND o.deleted_at IS NULL
            ORDER BY t.event DESC LIMIT 20""",(owner,owner))}
        for p in predictions: p["dispatch"]=dispatches.get(p["turn"])
        config=settings(db,owner)
        system_route=command_route(routes(db,owner))
        command_runs=[dict(r) for r in db.execute("""SELECT json_extract(d.decision,'$.tool') AS tool, count(*) AS count,
            sum(CASE WHEN t.state='done' THEN 1 ELSE 0 END) AS completed,
            coalesce(sum(json_extract(e.payload,'$.elapsed_ms')),0) AS elapsed_ms
            FROM rebuild_ace_dispatch d JOIN rebuild_turns t ON t.id=d.turn
            JOIN rebuild_sessions s ON s.id=t.session LEFT JOIN rebuild_session_options o ON o.session=s.id
            LEFT JOIN events e ON e.topic='rebuild.cognition.lookup.finished' AND e.actor=s.owner AND json_extract(e.payload,'$.chat_event')=t.event
            WHERE d.owner=? AND s.owner=? AND o.deleted_at IS NULL AND json_extract(d.decision,'$.kind')='direct_tool'
            GROUP BY json_extract(d.decision,'$.tool')""",(owner,owner))]
        command_recent=[{"turn":k,"dispatch":v} for k,v in dispatches.items() if v.get("kind")=="direct_tool"]
        from . import ace_memory_tasks
        return {"memory_tasks":ace_memory_tasks.view(db,owner),"system_route":system_route,"command_runs":command_runs,"command_recent":command_recent,"mode":config["mode"],"settings":config,"supported":{k:route_kind(v["steps"]) for k,v in routes(db,owner).items()},"advice":advice,"active_version":active["version"] if active else None,"capabilities":CAPABILITIES,"routes":routes(db,owner),"calls":calls,
                "shared_policy":shared_policy.configured(db) is not None,"private_sample_count":sum(r["route"] is not None for r in labels),"sample_count":sum(r["route"] is not None for r in training_labels),"samples":[{k:r[k] for k in ("turn","prompt","revision","route","route_revision","origin","created")} for r in labels[:30]],
                "versions":versions,"predictions":predictions}

TEACHING_PROTOCOL = (
    "\n任务：复盘 recent_dialogue 中各条真实交流，按 ace_routes 推荐当时适用的路线。"
    "推荐是教学意见而非已验证结果；省略无法判断的条目。"
    "逐条独立复盘本批次；以每条 visible_context 指向 context_pool 的历史和背景为当时交流可见资料，不能用后来对话或现在的记忆倒推。"
    "visible_context.complete 只表示可见上下文记录完整，不代表全会话历史完整；history_scope 表示当时历史覆盖范围，为空时不得推断全部历史可见。"
    "complete=false 或不能确定依据时省略该条。普通交流和现有资料足够的任务推荐直接交流；复杂计算或普通自检不等于需要独立复核。"
    "需要当前上下文没有的历史或其他资料时推荐前置认知；只有确实需要独立复核初答时推荐后置判决。"
    "不要仅凭回复说了不知道或自称记得来判断上下文是否充分，不要因执行过认知整理就推荐认知路线。"
    "recovery是初次交流后的补救执行回执；returned/partial仅表示取得全部或部分资料，empty表示未取得匹配，unavailable表示不可用，unknown表示未知；不是回复正确率。不要仅凭补救判定原路线错误，只有原始资料确实不足且前置认知更合适才推荐B；不确定则省略。"
    "可选字段 ace_routes 为数组，每项仅含 ref（recent_dialogue 的编号字符串）和 route（已列出的路线ID），最多本批次轮数（上限12项）。"
    "长期认知的 quote 可引用 recent_dialogue 中用户的连续原话；若不是 observation 本轮，long_term 另加 ref 指定该轮。"
    "总 JSON 不超过2200字符，优先保持原认知记录有效。"
)

def call_teaching_prompt(options):
    available={k:{"name":v["name"],"steps":v["steps"]} for k,v in options.items()}
    return ("\nACE教学：保留原JSON字段，可额外给出字符串 ace_route，"
            "依据本轮原始交流上下文推荐最适合的路线ID；这只是教学建议，不表示实际执行或验证。"
            "直接交流能满足需求就选直接路线；原上下文缺资料才选前置认知；真正需要独立复核才选后置判决。"
            "不要把本次检索新增资料当作原上下文已有资料；没有完整上下文且无法判断时省略。"
            "不能确定则省略，不为了教学改变原任务判断。路线资料："
            +json.dumps(available,ensure_ascii=False,separators=(",",":")))

def record_advice(store,owner,event,provider,slot,result,options,valid):
    # Only structured feedback from an actual completed call; no raw draft or result copy.
    route=result.get("ace_route") if isinstance(result,dict) else None
    status="invalid" if not valid else "unlabeled"
    revision=None
    if valid and isinstance(route,str) and route in options:
        revision=options[route]["revision"];status="teacher"
    else:
        route=None
    with store.transaction() as db:
        receipt=db.execute("""SELECT c.status FROM model_calls c JOIN rebuild_turns t ON t.event=c.event_seq
            JOIN rebuild_sessions s ON s.id=t.session WHERE c.event_seq=? AND c.provider=? AND c.slot=? AND s.owner=?""",
            (event,provider,slot,owner)).fetchone()
        if receipt and receipt["status"]=="done":
            db.execute("INSERT OR IGNORE INTO rebuild_ace_advice VALUES(?,?,?,?,?,?,?,?)",
                (owner,event,provider,slot,route,revision,status,time.time()))

def _web_override(db,owner,turn):
    row=db.execute("SELECT decision FROM rebuild_ace_dispatch WHERE owner=? AND turn=?",(owner,turn)).fetchone()
    return bool(row and json.loads(row["decision"]).get("reason")=="web_consent_preflight")

def finish_advice(db,owner,event,turn):
    if not _source(db,owner,turn) or _web_override(db,owner,turn): return
    rows=db.execute("SELECT route,route_revision,slot FROM rebuild_ace_advice WHERE owner=? AND event=? AND status='teacher'",(owner,event)).fetchall()
    distinct={(r["route"],r["route_revision"]) for r in rows}
    # Disagreement remains visible; don't manufacture a training label.
    if len(distinct)!=1: return
    route,revision=next(iter(distinct))
    known=routes(db,owner)
    if route not in known or known[route]["revision"]!=revision: return
    origin="teacher_context" if any(r["slot"] in ("rebuild-cognition-preflight","rebuild-cognition-judge") for r in rows) else "teacher"
    db.execute("INSERT OR IGNORE INTO rebuild_ace_labels VALUES(?,?,1,?,?,?,?,?)",
        (owner,turn,route,revision,origin,event,time.time()))

# Execution is selected by registered capability composition, never by a model
# name or arbitrary text from the route catalogue.
EXECUTABLE={
    ("dialogue",):"direct",
    ("cognition","dialogue"):"preflight",
    ("dialogue","cognition","dialogue?"):"postjudge",
}
def route_kind(steps):
    return EXECUTABLE.get(tuple(steps))

def settings(db,owner):
    owner=shared_policy.owner(db,owner)
    row=db.execute("SELECT mode,forced,auto_train FROM rebuild_ace_settings WHERE owner=?",(owner,)).fetchone()
    return {"mode":row["mode"],"forced":row["forced"],"auto_train":bool(row["auto_train"])} if row else {"mode":"auto","forced":None,"auto_train":True}

def save_settings(store,owner,mode,forced,auto_train):
    if mode not in ("auto","shadow","manual") or type(auto_train) is not bool: raise ValueError("invalid ACE settings")
    with store.transaction() as db:
        owner=shared_policy.owner(db,owner)
        if mode=="manual":
            item=routes(db,owner).get(forced) if isinstance(forced,str) else None
            if not item or not route_kind(item["steps"]): raise ValueError("route is not executable")
        else: forced=None
        db.execute("INSERT INTO rebuild_ace_settings VALUES(?,?,?,?) ON CONFLICT(owner) DO UPDATE SET mode=excluded.mode,forced=excluded.forced,auto_train=excluded.auto_train",(owner,mode,forced,int(auto_train)))
        return settings(db,owner)

def command_route(catalogue):
    # Preserve an operator's existing custom D route and trained parameters.
    key="D"
    if key in catalogue:
        key="D_tool"
        n=2
        while key in catalogue:
            key="D_tool"+str(n)
            n+=1
    return {"route":key,"name":"指令直接调用","steps":["tool"],"kind":"direct_tool"}

def recognize_command(prompt):
    from . import fflogs_commands
    args=fflogs_commands.parse(prompt)
    return {"tool":"fflogs","args":args} if args is not None else None

def choose_dispatch(db,owner,turn,prediction,*,cognition_available,web_allowed=False,direct_tool=None):
    cfg=settings(db,owner)
    catalogue=routes(db,owner)
    if direct_tool is not None:
        if direct_tool!="fflogs":raise ValueError("unknown direct command")
        route=command_route(catalogue)
        decision={"mode":cfg["mode"],"route":route["route"],"kind":"direct_tool","reason":"explicit_command","version":None,"scores":{},"revision":0,"steps":route["steps"],"tool":direct_tool}
        db.execute("INSERT OR IGNORE INTO rebuild_ace_dispatch VALUES(?,?,?)",(owner,turn,json.dumps(decision)))
        return decision
    p=prediction["scores"]
    chosen=None; reason="shadow"
    if cfg["mode"]=="manual":
        chosen=cfg["forced"];reason="manual"
    elif cfg["mode"]=="auto":
        reason="cold_start"
        if p:
            # Top-1, with a deterministic tie break. Scores remain visible for review.
            chosen=max(sorted(p),key=p.get);reason="learned"
            # Prefer a viable preflight route only when direct A narrowly leads B.
            # Preserve any other winning route and the original recorded scores.
            if (chosen=="A" and "B" in p and cognition_available
                    and route_kind(catalogue.get("A",{}).get("steps",[]))=="direct"
                    and route_kind(catalogue.get("B",{}).get("steps",[]))=="preflight"
                    and round(p["A"]-p["B"],12)<PREFER_B_MARGIN):
                chosen="B";reason="close_ab_prefer_b"
        # Explicit web consent needs a preflight opportunity, not a forced
        # network request. Retain the learned prediction for observation.
        if web_allowed and cognition_available and route_kind(catalogue.get("B",{}).get("steps",[]))=="preflight":
            chosen="B";reason="web_consent_preflight"
    item=catalogue.get(chosen)
    kind=route_kind(item["steps"]) if item else None
    if chosen and not kind: reason="unsupported_route"
    if kind in ("preflight","postjudge") and not cognition_available:
        kind=None;reason="cognition_unavailable"
    if cfg["mode"]=="auto" and not kind:
        # Never relabel a user-edited cognitive composition as direct dialogue.
        direct=[key for key,value in catalogue.items() if route_kind(value["steps"])=="direct"]
        chosen="A" if "A" in direct else (min(direct) if direct else None)
        item=catalogue.get(chosen)
        kind=route_kind(item["steps"]) if item else None
        if not kind: reason="direct_unavailable"
    decision={"mode":cfg["mode"],"route":chosen if kind else None,"kind":kind or "legacy",
              "reason":reason,"version":prediction["version"],"scores":p,
              "revision":item["revision"] if kind else None,"steps":item["steps"] if kind else None}
    db.execute("INSERT OR IGNORE INTO rebuild_ace_dispatch VALUES(?,?,?)",(owner,turn,json.dumps(decision)))
    return decision

def maybe_train(store,owner):
    # Active policies learn once per eligible new label, including a single label.
    with store.transaction(write=False) as db:
        owner=shared_policy.owner(db,owner)
        if not settings(db,owner)["auto_train"]: return None
        active=db.execute("SELECT version FROM rebuild_ace_active WHERE owner=?",(owner,)).fetchone()
    if active: return train(store,owner,automatic=True)
    # The existing bootstrap path remains for owners with no selected model.
    with store.transaction() as db:
        if not settings(db,owner)["auto_train"]: return None
        catalogue=routes(db,owner)
        rows=[r for r in _labels(db,owner) if r["route"] in catalogue and r["route_revision"]==catalogue[r["route"]]["revision"]]
        if len(rows)<12 or len({r["route"] for r in rows})<2: return None
        signature=hashlib.sha256(json.dumps([(r["turn"],r["revision"]) for r in rows]).encode()).hexdigest()
        prev=db.execute("SELECT * FROM rebuild_ace_training_attempt WHERE owner=?",(owner,)).fetchone()
        active=db.execute("""SELECT m.metrics FROM rebuild_ace_models m JOIN rebuild_ace_active a
            ON a.owner=m.owner AND a.version=m.version WHERE m.owner=?""",(owner,)).fetchone()
        valid=active and _valid_model(db,owner,json.loads(active["metrics"]))
        if prev and (prev["signature"]==signature or (valid and len(rows)<MAX_SAMPLES and len(rows)-prev["source_count"]<6 and len(rows)>=prev["source_count"])): return None
        db.execute("INSERT INTO rebuild_ace_training_attempt VALUES(?,?,?,?) ON CONFLICT(owner) DO UPDATE SET signature=excluded.signature,source_count=excluded.source_count,created=excluded.created",(owner,signature,len(rows),time.time()))
    return train(store,owner,automatic=True)

"""Owner-scoped MA evidence assessment for ACE. Model assets are loaded locally."""

import json
import math
import os
import re
import time
from functools import lru_cache
from threading import Lock

from . import ace, ma_advisor, ma_history_sync, ma_learning

_LOCK = Lock()
# A verbatim past-utterance question can be answered by finding the quoted
# words in an original user message. Other intents require interpretation.
_QUOTE = re.compile(
    r"我(?:以前|之前|曾经)?(?:有)?说过[“「]([^”」\n]{2,180})[”」](?:这句话)?吗[？?]?"
)


# Explicit autobiographical recall, not every question beginning with 我.
# This is a conservative dispatch cue, not a semantic answer classifier.
_RE_RECALL = re.compile(
    r"(还记得|你记得|你忘了|我(?:以前|之前|曾经)(?:说|提|告诉|用|选|喜欢)[^。！？?\n]{0,35}(?:什么|哪个|哪种|哪里|吗|没有|多少)|"
    r"来着[？?。！!\s]*$|(?:我|我的)(?:最)?(?:喜欢|爱吃|偏好|习惯|名字|昵称|生日|"
    r"养的|用的|买的|说过的|选的|住的|常用的)[^。！？?\n]{0,35}"
    r"(?:什么|哪(?:个|种|里|儿|些|位)?|多少|几[年月日个只]|是谁))"
)
_MAX_CANDIDATES = 3
_NON_ANSWER = re.compile(r"^(?:(?:我|暂时|目前|还|确实|不太|也|真的)\s*)*(?:不知道|不清楚|不确定|没印象|没记住|不记得|无法确认)[。！!？?\s]*$")


def recall_cue(query):
    return bool(_RE_RECALL.search(query))


def answer_like(c):
    return (c["id"].endswith(":user") and not recall_cue(c["text"]) and not any(c[k] for k in
            ("cand_is_question","is_ack","subj_mismatch","slot_miss","scalar_unmet")))


def non_answer(c):
    return bool(c["id"].endswith(":ai") and _NON_ANSWER.fullmatch(c["text"].strip()))


def evidence_lead(ranked):
    """Independent original-statement lane, not compared against question echoes.

    Select a potentially useful statement for review, never certify its truth
    from this heuristic. Reject very weak standalone/contextual similarity.
    """
    pool=[c for c in ranked if answer_like(c) and relevance(c)>=0.35]
    if not pool:
        return None
    return max(pool,key=lambda c:(relevance(c),c["joint_score"],c["id"]))


def relevance(c):
    # Prefer standalone evidence too; Q->A context can over-rank old questions.
    return max(c["bge_dense"], c["bge_qa_ctx"])


def diverse_leads(ranked, vectors, primary, reserved=(), type_bonuses=None):
    """Bounded, relevance-aware MMR; never pad with unrelated or duplicate leads.

    Keep primary and verified correction pairs. Prefer a distinct statement
    over multiple paraphrases of an old question. Similar contradictory facts
    remain eligible; exact duplicates do not add evidence.
    """
    if not ranked:
        return []
    chosen=[primary]
    used={primary["id"],*reserved}
    normalized=lambda c: re.sub(r"[\s。，！？、；：,.!?;:]+","",c["text"]).casefold()
    # Do not compare reserved correction pairs away; they are added by caller.
    floor=max(0.35,max(relevance(c) for c in ranked)-0.26)
    top=max(c["joint_score"] for c in ranked) or 1.0
    pool=[c for c in ranked if c["id"] not in used and relevance(c)>=floor and not non_answer(c)]
    while pool and len(chosen)+len(reserved)<_MAX_CANDIDATES:
        def redundant(c,p):
            if normalized(c)==normalized(p):
                return True
            # Old questions may ground a topic, but near-paraphrases of the
            # same unresolved question should not exhaust the evidence budget.
            c_question=c["cand_is_question"] or recall_cue(c["text"])
            p_question=p["cand_is_question"] or recall_cue(p["text"])
            if c_question and p_question:
                return float(vectors[c["id"]] @ vectors[p["id"]])>=0.80
            return False
        eligible=[c for c in pool if not any(redundant(c,p) for p in chosen)]
        if not eligible: break
        def merit(c):
            sim=max(float(vectors[c["id"]] @ vectors[p["id"]]) for p in chosen)
            same_turn=any(c["id"].rsplit(":",1)[0]==p["id"].rsplit(":",1)[0] for p in chosen)
            same_kind=any(answer_like(c)==answer_like(p) for p in chosen)
            return (0.6*c["joint_score"]/top+0.4*relevance(c)
                    +0.16*answer_like(c)-0.36*max(0.,sim)
                    -0.15*same_turn-0.05*same_kind
                    +max(-.10,min(.10,(type_bonuses or {}).get(c["id"],0.))))
        best=max(eligible,key=lambda c:(merit(c),c["joint_score"],c["id"]))
        chosen.append(best)
        pool.remove(best)
    return chosen


def configured():
    return os.environ.get("SYNORA_MA_MODEL_CACHE")


@lru_cache(maxsize=1)
def _models(path):
    from .ma_runtime.encoder import BGESmallZhEmbedder
    from .ma_runtime.ranker import PARAMETERS

    return BGESmallZhEmbedder(path), json.loads(PARAMETERS.read_text())


def warm_history(store, owner, *, budget_seconds=1.5):
    """Best-effort prepare the next turn's existing document vectors.

    No model API, no writes, no guessed question. A foreground turn always
    reads live sources again and revalidates the history cache by owner/digest.
    """
    path = configured()
    if not path:
        return 0
    started = time.monotonic()
    with store.transaction(write=False) as db:
        if db.execute("SELECT 1 FROM rebuild_turns WHERE state='pending' AND created>=? LIMIT 1",
                      (time.time()-180,)).fetchone():
            return 0
        rows = ma_history_sync.safe_events(
            ma_advisor.history(db, owner, "", before=time.time())
        )
    warmed = 0
    # Yield the inference lock between small batches; never queue behind an
    # active query, and do not warm archive candidates (they depend on a cue).
    while warmed < 64 and time.monotonic()-started < budget_seconds:
        with store.transaction(write=False) as db:
            if db.execute("SELECT 1 FROM rebuild_turns WHERE state='pending' AND created>=? LIMIT 1",
                          (time.time()-180,)).fetchone():
                break
        if not _LOCK.acquire(blocking=False):
            break
        try:
            encoder, _ = _models(path)
            encoder.begin_history(owner, rows)
            try:
                count = encoder.warm_history_batch(rows, limit=8)
            finally:
                encoder.end_history()
        finally:
            _LOCK.release()
        warmed += count
        if count < 8:
            break
    return warmed


def prepare(db, owner, request, query, before, visible, archive):
    from . import ma_archive

    recent = ma_advisor.history(db, owner, request, before=before)
    older = (
        ma_archive.retrieve(
            db, owner, request, query, before=before, recent=recent, visible=visible
        )
        if archive
        else []
    )
    rows = ma_history_sync.safe_events(older + recent)
    feedback = ma_learning.fact_history(db, owner, rows)
    # Existing exact-cue relevance ratings carry utility only.
    if ma_learning.exists(db):
        for rating in db.execute(
            "SELECT * FROM rebuild_ma_rating WHERE owner=? AND cue_digest=?",
            (owner, ma_learning.hash_body(query)),
        ):
            if ma_learning.valid(db, owner, rating):
                feedback.setdefault(rating["ref"], []).append(
                    dict(
                        reward=rating["rating"],
                        prompt=query,
                        age_turns=0,
                        source="relevance",
                    )
                )
    from . import ma_supersedes
    base = rows, {r["id"] for r in older}, feedback, ma_supersedes.live_links(db,owner,rows,before)
    if os.environ.get("SYNORA_MA_EVIDENCE_MODE") in ("shadow","review"):
        try:
            from .ma_runtime.relation_candidates import shadow_query
            return (*base, shadow_query(db,owner,query,rows,visible,request,include_refs=True))
        except Exception:
            return (*base, {"state":"unavailable"})
    return base


def propose(snapshot, owner, request, query, dispatch, before, visible, *, type_policy=None):
    from .ma_runtime.intent import classify, grounding
    from .ma_runtime.ranker import assess, gate
    from .ma_runtime.retrieval import signals
    from .ma_runtime.encoder import call_ma_bridge

    rows, archived, feedback, *extra = snapshot
    links = extra[0] if extra else {}
    from .ma_runtime.activity import query_temporal_intent

    temporal = query_temporal_intent(query)
    day = before / 86400
    visible_refs = {t + ":" + role for t in visible for role in ("user", "ai")}
    prior = next(
        (
            r["text"]
            for r in reversed(rows)
            if r["id"] in visible_refs and r["id"].endswith(":ai")
        ),
        "",
    )
    by_id = {r["id"]: r for r in rows}
    report = dict(
        history_events=len(rows),
        evidence_validity="unchecked",
        conflict="unknown",
        sufficient=False,
        explanation_required=True,
    )
    if len(extra) > 1:
        from .ma_runtime.combined_evidence import public_graph
        report["relation_shadow"] = public_graph(extra[1])
    proposal = dict(
        owner=owner,
        request=request,
        route=dispatch.get("route"),
        candidates=[],
        diagnostics=report,
        reason="calibrated_rejection",
    )
    report["verbatim_query"] = bool(_QUOTE.fullmatch(query.strip()))
    report["recall_cue"] = recall_cue(query)
    if not rows or not ma_learning.safe(query):
        proposal["reason"] = "empty_or_excluded"
        report["review_required"] = bool(not rows and ma_learning.safe(query) and report["recall_cue"])
        return proposal
    packet = dict(
        qid=request, q=query, day=day, visible=list(visible_refs & by_id.keys())
    )
    confirmations = {
        ref: [
            {"created": r["created"], "reward": r["reward"]}
            for r in records
            if r.get("source") == "user"
        ]
        for ref, records in feedback.items()
    }
    bridge_started = time.perf_counter()
    raw = call_ma_bridge(
        dict(
            rows=rows,
            queries=[packet],
            previous=[prior],
            feedback=confirmations,
            now=before * 1000,
        )
    )
    report['bridge_ms'] = round((time.perf_counter()-bridge_started)*1000, 2)
    intent, pg = classify(
        query,
        grounding(
            raw["results"][0], raw["cuesByRow"], rows, day, raw["previousCues"][0]
        ),
    )
    literal = _QUOTE.fullmatch(query.strip())
    visible_hit = bool(
        literal
        and any(
            literal[1] in r["text"]
            for r in rows
            if r["id"] in visible_refs and r["id"].endswith(":user")
        )
    )
    report.update(
        intent=intent,
        grounding=pg,
        verbatim_query=bool(literal),
        visible_hit=visible_hit,
    )
    lock_started = time.perf_counter()
    with _LOCK:
        report["lock_wait_ms"] = round((time.perf_counter()-lock_started)*1000, 2)
        load_started = time.perf_counter()
        encoder, params = _models(configured())
        report["encoder_load_ms"] = round((time.perf_counter()-load_started)*1000, 2)
        encoder.begin_history(owner, rows)
        try:
            encoded_before = encoder.total_encoded
            signal_started = time.perf_counter()
            case = signals(rows, [packet], encoder, ma_res=raw)[0]
            report["signals_ms"] = round((time.perf_counter()-signal_started)*1000, 2)
            report["bge_ms"] = round(case["timing_split_ms"]["bge"], 2)
            report["bm25_ms"] = round(case["timing_split_ms"]["bm25"], 2)
            report["new_encoded"] = encoder.total_encoded-encoded_before
            ranked, probability, accepted = assess(case, params)
            if ranked:
                original = ranked[0]["id"]
                max_sim = max(c["bge_qa_ctx"] for c in ranked)
                for c in ranked:
                    relevant = c["bge_qa_ctx"] >= max(0.50, max_sim - 0.12)
                    cred, utility = ma_learning.fact_weights(
                        feedback.get(c["id"], []), query, encoder, relevant
                    )
                    importance = 1 + 0.15 * relevant * raw["retentions"].get(
                        c["id"], 0.0
                    )
                    c["joint_score"] = (
                        joint_score(c, max_sim, intent, temporal, day, cred)
                        * utility
                        * importance
                    )
                ranked.sort(key=lambda c: (-c["joint_score"], c["id"]))
                if original != ranked[0]["id"]:
                    # Preserve the R1 feature scale. The final top two can now
                    # have a negative R1 margin, so use the higher-cost gate.
                    probability, accepted = gate(case, ranked, params, "1to2")
                    report["gate_policy"] = "1to2"
                else:
                    report["gate_policy"] = "1to1"
                # Reuse document vectors already encoded by signals(). Only
                # bounded ranked history is used and no additional inference.
                vectors=dict(zip((c["id"] for c in ranked),
                                 encoder.encode([c["text"] for c in ranked])))
            else:
                vectors={}
        finally:
            encoder.end_history()
    report.update(
        raw_candidates=len(ranked), gate_probability=probability, gate_accepted=accepted
    )
    if visible_hit:
        report.update(
            evidence_validity="visible_user_quote",
            sufficient=True,
            conflict="not_applicable",
            explanation_required=False,
        )
    # The calibrated gate controls confidence, not whether MA can offer a lead.
    # Never offer visible, excluded, or unversioned sources.
    original_top = ranked[0]["id"] if ranked else None
    ranked = [c for c in ranked if c["id"] in by_id and c["id"] not in visible_refs
              and ma_learning.safe(c["text"])]
    if ranked and not literal and report["recall_cue"]:
        # Preserve the trained ranking except where a comparably related
        # original statement can supply evidence instead of a historical question.
        if not answer_like(ranked[0]):
            fact=evidence_lead(ranked)
            if fact is not None:
                ranked.remove(fact)
                ranked.insert(0,fact)
                report["primary_reranked_for_evidence"]=True
    # Narrow exact-structure evidence: only resolve a competing complete
    # value, never globally privilege tags or promote them to verified facts.
    structure_mode=os.environ.get("SYNORA_MA_STRUCTURED_LABELS","review")
    structure_unmatched=False
    if (structure_mode in ("shadow","review") and ranked and not literal
            and temporal not in ("historical","cred_verify")):
        from .ma_runtime.structured_labels import decision, review_allowed
        protected={c["id"] for c in ranked if links.get(c["id"]) or any(
            f.get("reward")==-2 for f in feedback.get(c["id"],[]))}
        allowed=review_allowed(query,intent,accepted,dispatch.get("route"),bool(protected))
        lead,state=decision(query,ranked,protected=protected,eligible=answer_like) if allowed else (None,"protected_intent")
        report["structured_label_state"]=state
        if structure_mode=="review":
            structure_unmatched=state=="unmatched_competing_value"
            if lead is not None:
                ranked.remove(lead)
                ranked.insert(0,lead)
                report["structured_label_reranked"]=True
            if structure_unmatched:
                accepted=False
                report["gate_accepted"]=False
                report["gate_probability_basis"]="before_structure_mismatch"
    if ranked and ranked[0]["id"] != original_top:
        accepted = False
        report["gate_accepted"] = False
        report["gate_probability_basis"] = "before_evidence_rerank"
    if ranked:
        c = ranked[0]
        ref = c["id"]
        turn, role = ref.rsplit(":", 1)
        proposal["candidates"].append(
            dict(
                ref=ref,
                turn=turn,
                role=role,
                score=c["joint_score"],
                gain=c["ma_G"],
                digest=ma_advisor._digest(c["text"]),
                origin="archive" if ref in archived else "recent",
                confidence="calibrated" if accepted else "tentative",
            )
        )
        proposal["reason"] = "calibrated_candidate" if accepted else "tentative_candidate"
        report["candidate_confidence"] = "calibrated" if accepted else "tentative"
        report["candidate_similarity"] = c["bge_qa_ctx"]
        ratings = {r["reward"] for r in feedback.get(ref, []) if abs(r["reward"]) == 2}
        # Relevance is not sufficiency. Permit a bounded historical excerpt
        # on an existing A route only, without upgrading B/C to A.
        report["semantic_context_eligible"] = bool(
            accepted and not literal and answer_like(c)
            and not any(c[k] for k in ("cand_is_question", "is_ack",
                "subj_mismatch", "q_curr", "rel_t", "slot_miss", "scalar_unmet"))
            and -2 not in ratings
            and intent not in ("direct_correction", "accuse_omission", "prior_statement_check")
        )
        # A correction link describes a specific old/new statement pair.
        # Do not erase or globally downrank the old utterance.
        if not literal and not c["q_hist"] and temporal != "historical" and intent != "prior_statement_check" and links.get(ref):
            report.update(conflict="linked_correction", sufficient=False,
                          explanation_required=True, semantic_context_eligible=False)
            # Give B the newer evidence when it is part of the live candidate pool.
            for link in reversed(links[ref]):
                new_ref = link["new_turn"] + ":user"
                new = by_id.get(new_ref)
                if new and new_ref not in visible_refs and new_ref != ref:
                    if (ma_advisor._digest(new["text"]) != link["new_digest"]
                        or link["new_quote"] not in new["text"][:360]
                        or link["old_quote"] not in c["text"][:360]):
                        continue
                    proposal["candidates"].append(dict(
                        ref=new_ref, turn=link["new_turn"], role="user",
                        score=0.0, gain=0.0, digest=link["new_digest"],
                        origin="correction", supersedes=ref,
                        old_quote=link["old_quote"], new_quote=link["new_quote"]))
                    break
        elif not literal and (c["rel_t"] and c["q_curr"] or -2 in ratings):
            report.update(
                conflict="explicit_correction"
                if -2 in ratings
                else "possible_temporal_versions",
                sufficient=False,
                explanation_required=True,
            )
        # A correction pair takes precedence over diversity. Additional leads
        # are always tentative and never inherit the primary gate certificate.
        if not literal:
            reserved=tuple(item["ref"] for item in proposal["candidates"][1:])
            leads=diverse_leads(ranked,vectors,c,reserved)
            if type_policy is not None:
                report["dialogue_type_learning"]={k:v for k,v in type_policy.items() if k!="bonuses"}
                # Only independent tentative slots may compete. Exact values,
                # corrections and historical verification remain unchanged.
                if (type_policy.get("query_types") and not visible_hit
                    and report.get("conflict") in ("unknown","not_applicable")
                    and temporal not in ("historical","cred_verify")
                    and intent not in ("direct_correction","prior_statement_check","user_self_correction")
                    and report.get("structured_label_state") not in ("unmatched_competing_value",)
                    and not report.get("structured_label_reranked")):
                    from .ma_runtime.structured_labels import explicit_values
                    if not explicit_values(query):
                        alternate=diverse_leads(ranked,vectors,c,reserved,type_policy.get("bonuses"))
                        report["dialogue_type_learning"].update(
                            baseline=[v["id"] for v in leads],alternate=[v["id"] for v in alternate])
                        if type_policy.get("mode")=="review":leads=alternate
            for lead in leads[1:]:
                lead_ref=lead["id"]
                lead_turn,lead_role=lead_ref.rsplit(":",1)
                proposal["candidates"].append(dict(
                    ref=lead_ref,turn=lead_turn,role=lead_role,
                    score=lead["joint_score"],gain=lead["ma_G"],
                    digest=ma_advisor._digest(lead["text"]),
                    origin="archive" if lead_ref in archived else "recent",
                    confidence="tentative"))
        report["diverse_candidates"]=len(proposal["candidates"])
        # ACE sees the weak lead even if it does not schedule a selector.
        # The similarity floor is a provisional routing heuristic, NOT an
        # exclusion threshold for MA. Avoid paying for every unrelated turn.
        report["review_required"] = bool(
            not report.get("sufficient")
            and not report.get("semantic_context_eligible")
            and (structure_unmatched or max(relevance(lead) for lead in ranked) >= 0.45 or report["recall_cue"] or literal or c["q_hist"]
                 or intent in ("prior_statement_check", "accuse_omission",
                               "direct_correction", "uncertain_tentative"))
        )
    elif report["recall_cue"] and not report["sufficient"]:
        report["review_required"] = True
    # Primary route, calibrated gate, and candidate list remain unchanged.
    if os.environ.get("SYNORA_MA_EVIDENCE_MODE") in ("shadow","review"):
        try:
            from .ma_runtime.evidence_policy import evaluate, diagnostics
            from .ma_runtime.combined_evidence import select
            args=dict(literal=bool(literal),conflict=report.get("conflict","unknown"),
                      limit=_MAX_CANDIDATES)
            report["evidence_policy_shadow"]=diagnostics(evaluate(
                query,ranked,rows,proposal["candidates"],**args))
            report["combined_evidence_shadow"]=diagnostics(select(
                query,ranked,rows,proposal["candidates"],extra[1] if len(extra)>1 else {},**args))
        except Exception:
            report["evidence_policy_shadow"]={"state":"unavailable"}
            report["combined_evidence_shadow"]={"state":"unavailable"}
    # Independent v3 channel. Only tentative extra original statements, never
    # alter the existing rank, gate, route, correction pair or direct projection.
    if (os.environ.get("SYNORA_MA_M2_MODE","review") in ("review","shadow")
            and proposal["candidates"] and not literal and not visible_hit
            and temporal not in ("historical","cred_verify")
            and intent not in ("direct_correction","prior_statement_check","user_self_correction")
            and report.get("conflict") in ("unknown","not_applicable")
            and (dispatch.get("route")=="B" or
                 (dispatch.get("route")=="A" and report.get("review_required")))):
        try:
            from .ma_runtime.m2_recall import recall
            from .ma_runtime.retrieval import query_subject_intent, candidate_subject_profile
            from .ma_runtime.structured_labels import explicit_values
            # Exact structured values already have their own verified review.
            if not explicit_values(query):
                q_self,q_other,_=query_subject_intent(query)
                excluded={x["ref"] for x in proposal["candidates"]}|visible_refs
                norm=lambda t:re.sub(r"[\s。，！？、；：,.!?;:]+","",t).casefold()
                seen={norm(by_id[x["ref"]]["text"]) for x in proposal["candidates"] if x["ref"] in by_id}
                eligible={}
                for ref,r in by_id.items():
                    if (ref in excluded or not ref.endswith(":user") or
                        ref.rsplit(":",1)[0]==request or r["day"]>day or
                        not _statement_body(r["text"]) or links.get(ref) or
                        any(f.get("source")=="user" and f.get("reward")==-2
                            for f in feedback.get(ref,[])) or norm(r["text"]) in seen):
                        continue
                    p=by_id.get(r["parent"],{})
                    a,b,_=candidate_subject_profile(r["text"],p.get("text",""))
                    if (q_self and b) or (q_other and a):continue
                    eligible[ref]=r
                if eligible:
                    with _LOCK:
                        encoder,_=_models(configured())
                        encoder.begin_history(owner,rows)
                        try:
                            extra_scores,diag=recall(rows,raw,query,day,encoder,eligible,excluded)
                        finally:
                            encoder.end_history()
                    report["m2"]=diag
                    if os.environ.get("SYNORA_MA_M2_MODE","review")=="review":
                        added=[]
                        for ref,score in extra_scores:
                            r=eligible[ref];key=norm(r["text"])
                            if key in seen:continue
                            seen.add(key)
                            added.append(dict(ref=ref,turn=ref.rsplit(":",1)[0],role="user",
                                score=score,gain=0.,digest=ma_advisor._digest(r["text"]),
                                origin="archive" if ref in archived else "recent",
                                confidence="tentative",retriever="M2"))
                        proposal["candidates"].extend(added[:2])
                        report["m2"]["offered"]=len(added[:2])
        except Exception as exc:
            report["m2"]={"state":"unavailable","error":type(exc).__name__}
    return proposal


# This second pass is explicitly requested by the already-running B selector.
# It focuses on original user statements across the owner's existing MA scope,
# rather than allowing old questions or assistant guesses to occupy the pool.
_RE_RECALL_PROMPT = re.compile(
    r"^(?:(?:请|那|再|你|仔细|好好|继续|重新|先|帮我|给我|试着)\s*)*(?:想想|想一想|想一下|想一想看|回忆一下|查一下|找找|查查|看看|记得吗|知道吗|猜猜)[。！!？?呀啊吧呢\s]*$"
)

def _statement_body(body):
    from .ma_runtime.retrieval import _RE_ACK
    body=body.strip()
    return (bool(body) and ma_learning.safe(body)
            and not recall_cue(body)
            and not body.endswith(("？","?"))
            and not _RE_RECALL_PROMPT.fullmatch(body)
            and not (len(body)<=16 and _RE_ACK.search(body)))


def secondary_proposal(snapshot, owner, request, query, before, visible):
    """Bounded semantic recall using the existing local MA encoder and scope.

    The query is a search cue, not evidence. Results are unverified historical
    user utterances; no selector-supplied text becomes a memory fact. Reuse the
    encoder cache and learning weights, but keep this lane's score separate
    from the trained primary ranker.
    """
    rows, archived, feedback, *extra = snapshot
    links = extra[0] if extra else {}
    visible=set(visible)
    by_id={r["id"]:r for r in rows}
    result=dict(owner=owner,request=request,route="B",candidates=[],
                reason="secondary_recall",diagnostics={})
    if not ma_learning.safe(query):
        return result
    from .ma_runtime.retrieval import query_subject_intent, candidate_subject_profile
    from .ma_runtime.activity import query_temporal_intent
    historical=query_temporal_intent(query)=="historical"
    q_self,q_other,_=query_subject_intent(query)
    eligible=[]
    for r in rows:
        ref=r["id"]
        if (not ref.endswith(":user") or ref.rsplit(":",1)[0] in visible
            or ref.rsplit(":",1)[0]==request or not _statement_body(r["text"])):
            continue
        parent=by_id.get(r["parent"])
        parent_text=parent["text"] if parent else ""
        c_self,c_other,_=candidate_subject_profile(r["text"],parent_text)
        if (q_self and c_other) or (q_other and c_self):
            continue
        # Do not surface a superseded statement as the current answer when
        # a verified correction is already known. Historical queries may
        # still retrieve it, with its original date and correction marker.
        if not historical and (links.get(ref) or any(
                f.get("source")=="user" and f.get("reward")==-2
                for f in feedback.get(ref,[]))):
            continue
        eligible.append(r)
    result["diagnostics"]["statement_pool"]=len(eligible)
    if not eligible:
        return result
    with _LOCK:
        encoder,_=_models(configured())
        encoder.begin_history(owner,rows)
        try:
            vectors=encoder.encode([r["text"] for r in eligible])
            cue=encoder.encode([query],is_query=True)[0]
            sims=vectors@cue
            scored=[]
            for i,r in enumerate(eligible):
                similarity=float(sims[i])
                if similarity<0.35:
                    continue
                cred,utility=ma_learning.fact_weights(feedback.get(r["id"],[]),query,encoder,True)
                score=similarity*(0.55+0.45*cred)*utility
                scored.append(dict(row=r,index=i,similarity=similarity,score=score))
            if not scored:
                return result
            # Keep all leads plausibly related and distinct. Never fill three
            # slots just for a count; similar but conflicting facts survive.
            best=max(c["similarity"] for c in scored)
            pool=[c for c in scored if c["similarity"]>=max(0.35,best-0.15)]
            chosen=[]
            norm=lambda text:re.sub(r"[\s。，！？、；：,.!?;:]+","",text).casefold()
            while pool and len(chosen)<_MAX_CANDIDATES:
                distinct=[c for c in pool if all(
                    norm(c["row"]["text"])!=norm(p["row"]["text"]) for p in chosen)]
                if not distinct:
                    break
                def merit(c):
                    redundancy=max((float(vectors[c["index"]]@vectors[p["index"]])
                                    for p in chosen),default=0.0)
                    return c["score"]-0.12*max(0.,redundancy)
                lead=max(distinct,key=lambda c:(merit(c),c["similarity"],c["row"]["id"]))
                chosen.append(lead)
                pool.remove(lead)
        finally:
            encoder.end_history()
    for lead in chosen:
        r=lead["row"];ref=r["id"]
        result["candidates"].append(dict(
            ref=ref,turn=ref.rsplit(":",1)[0],role="user",
            score=lead["score"],gain=0.0,digest=ma_advisor._digest(r["text"]),
            origin="archive" if ref in archived else "recent",
            confidence="tentative",similarity=lead["similarity"],
            historical_day=r["day"],superseded=bool(links.get(ref))))
    # Optional limited rollout: only the already-requested B review lane.
    # No new route, no fact promotion; live source revalidation remains in
    # secondary_recall. Preserve corrections, historical and literal queries.
    if os.environ.get("SYNORA_MA_EVIDENCE_MODE") in ("shadow","review"):
        try:
            from .ma_runtime.combined_evidence import select
            from .ma_runtime.evidence_policy import diagnostics
            ranked=[dict(id=c["row"]["id"],text=c["row"]["text"],
                         bge_dense=c["similarity"]) for c in sorted(
                         scored,key=lambda c:(-c["score"],c["row"]["id"]))]
            pool={c["row"]["id"]:c for c in scored}
            old=result["candidates"]
            protected=(query_temporal_intent(query) in ("historical","cred_verify")
                       or bool(_QUOTE.fullmatch(query.strip()))
                       or bool(re.search(r"纠正|说过|原话|你忘了|不对|记错",query))
                       or bool(links)) or any(
                links.get(ref) or any(f.get("source")=="user" and f.get("reward")==-2
                for f in feedback.get(ref,[])) for ref in pool)
            decision=select(query,ranked,rows,old,extra[1] if len(extra)>1 else {},
                            literal=protected,limit=_MAX_CANDIDATES)
            result["diagnostics"]["combined_evidence"]=diagnostics(decision)
            if os.environ.get("SYNORA_MA_EVIDENCE_MODE")=="review" and decision["state"] in ("graph_candidate","support_candidate","no_slot_support"):
                chosen_refs=decision["refs"]
                replacement=[]
                for ref in chosen_refs:
                    lead=pool[ref]; r=lead["row"]
                    replacement.append(dict(ref=ref,turn=ref.rsplit(":",1)[0],
                        role="user",score=lead["score"],gain=0.0,digest=ma_advisor._digest(r["text"]),
                        origin="archive" if ref in archived else "recent",confidence="tentative",
                        similarity=lead["similarity"],historical_day=r["day"],superseded=bool(links.get(ref))))
                result["candidates"]=replacement
        except Exception:
            result["diagnostics"]["combined_evidence"]={"state":"unavailable"}
    return result


def secondary_recall(store,owner,request,query,*,before,visible,archive,observe=None):
    """Read the turn-scoped snapshot, then revalidate source versions before use."""
    def observed(payload):
        if observe is not None:
            try:
                observe(payload)
            except Exception:
                pass  # Observation must never change the retrieval result.
    if not configured() or not ma_learning.safe(query):
        observed({"status":"unavailable","candidates":[],"returned_refs":[]})
        return {"source":"ma_secondary_recall","status":"unavailable","evidence":[]}
    with store.transaction(write=archive) as db:
        snapshot=prepare(db,owner,request,query,before,visible,archive)
    proposal=secondary_proposal(snapshot,owner,request,query,before,visible)
    evidence=[]
    with store.transaction(write=False) as db:
        for excerpt in ma_advisor.previews(db,owner,request,proposal):
            item=next(c for c in proposal["candidates"] if c["ref"]==excerpt["source"][3:])
            if not ma_learning.safe(ma_advisor._source(db,owner,item["turn"],"user")):
                continue
            evidence.append(dict(source="ma_historical_dialogue",ref=item["ref"],
                role="user",quote=excerpt["quote"],
                status="historical_dialogue_not_verified_fact",
                confidence="tentative",created=round(item["historical_day"]*86400,3),
                superseded=item["superseded"]))
    observed({"status":"candidates" if evidence else "no_candidate",
              "statement_pool":proposal["diagnostics"].get("statement_pool",0),
              "candidates":[{k:c[k] for k in ("ref","role","score","gain","origin","digest","similarity") if k in c}
                            for c in proposal["candidates"][:3]],
              "returned_refs":[e["ref"] for e in evidence]})
    return dict(source="ma_secondary_recall",
                status="candidates" if evidence else "no_candidate",
                evidence=evidence,statement_pool=proposal["diagnostics"].get("statement_pool",0))


def joint_score(c, max_sim, intent, temporal, day, credibility):
    from .ma_runtime.activity import _RE_THIRD_PARTY_ONLY

    # Softplus preserves the R1 logit order and makes R2 multiplication positive.
    logit = c["score"]
    long_weight = max(0.0, logit) + math.log1p(math.exp(-abs(logit)))
    verify = intent == "prior_statement_check" or temporal == "cred_verify"
    f_cred = (
        (0.25 + 0.75 * credibility**1.2) if verify else (0.45 + 0.55 * credibility**1.2)
    )
    eligible = (
        not verify
        and temporal != "historical"
        and not c["q_hist"]
        and not _RE_THIRD_PARTY_ONLY.search(c["text"])
        and not c["cand_is_question"]
        and not c["is_ack"]
        and not c["subj_mismatch"]
        and credibility >= 0.45
        and c["bge_qa_ctx"] >= max(0.45, max_sim - 0.12)
    )
    activity = math.tanh(2 ** (-max(0.0, (day - c["day"]) * 24) / 8))
    return long_weight * f_cred * (1 + 1.8 * eligible * activity)


def finalize(db, owner, request, base, report, available, web):
    if (
        base.get("mode") != "auto"
        or web
        or base.get("route") not in ("A", "B")
        or not available
    ):
        return base
    routes = ace.routes(db, owner)
    if any(
        ace.route_kind(routes.get(r, {}).get("steps", [])) != k
        for r, k in (("A", "direct"), ("B", "preflight"))
    ):
        return base
    if report.get("sufficient"):
        route, reason = "A", "validated_verbatim_evidence"
    elif (
        report.get("conflict") in ("explicit_correction", "possible_temporal_versions", "linked_correction")
        or report.get("verbatim_query")
        or report.get("review_required")
        or report.get("intent")
        in ("prior_statement_check", "accuse_omission", "direct_correction")
    ):
        route, reason = "B", "memory_requires_interpretation"
    else:
        return base
    item = routes[route]
    result = {
        **base,
        "baseline_route": base["route"],
        "baseline_reason": base["reason"],
        "route": route,
        "kind": ace.route_kind(item["steps"]),
        "steps": item["steps"],
        "revision": item["revision"],
        "reason": reason,
    }
    db.execute(
        "UPDATE rebuild_ace_dispatch SET decision=? WHERE owner=? AND turn=?",
        (json.dumps(result), owner, request),
    )
    return result


def projection(db, owner, request, query, proposal, messages):
    """Certify only a historical user utterance whose literal text answers this request."""
    from . import cognition
    from .layers import BUDGET

    match = _QUOTE.fullmatch(query.strip())
    if not match:
        return None
    report = proposal["diagnostics"]
    if report.get("visible_hit"):
        # The fitted context may truncate or transform a stored message.
        report["visible_hit"] = any(
            m["role"] == "user" and not m.get("_source") and match[1] in m["content"] for m in messages[1:-1]
        )
        if report["visible_hit"]:
            return None
        report.update(
            sufficient=False, explanation_required=True, evidence_validity="unchecked"
        )
    for excerpt in ma_advisor.previews(db, owner, request, proposal):
        if excerpt["role"] != "user" or match[1] not in excerpt["quote"]:
            continue
        ref = excerpt["source"][3:]
        item = dict(
            source="ma_historical_dialogue",
            ref=ref,
            role="user",
            quote=excerpt["quote"],
            status="historical_dialogue_not_verified_fact",
        )
        projected = cognition._context_messages(messages, {"evidence": [item]})
        if sum(len(m["content"]) for m in projected) <= BUDGET:
            report.update(
                evidence_validity="version_checked_user_quote",
                sufficient=True,
                conflict="not_applicable",
                explanation_required=False,
            )
            # Preserve the exact matching excerpt for the observation receipt,
            # not the first ranked candidate (which can be a different source).
            report["_projection_ref"]=ref
            return projected
    return None


def semantic_projection(db, owner, request, proposal, messages, dispatch, *, web=False):
    """Add historical context to an existing automatic A route, never certify a fact."""
    from . import cognition
    from .layers import BUDGET

    report = proposal.get("diagnostics", {})
    if (web or dispatch.get("mode") != "auto" or dispatch.get("route") != "A"
        or dispatch.get("kind") != "direct" or not report.get("gate_accepted")
        or not report.get("semantic_context_eligible") or report.get("verbatim_query")
        or report.get("conflict") not in ("unknown", "not_applicable")):
        return None
    for excerpt in ma_advisor.previews(db, owner, request, proposal):
        if excerpt["role"] != "user":
            continue
        ref = excerpt["source"][3:]
        item = next((c for c in proposal["candidates"] if c["ref"] == ref), None)
        if item is None or item["ref"] != proposal["candidates"][0]["ref"] or not ma_learning.safe(ma_advisor._source(db, owner, item["turn"], "user")):
            continue
        if any(excerpt["quote"] in m["content"] for m in messages):
            continue
        projected = cognition._context_messages(messages, {"evidence": [{
            "source": "ma_historical_dialogue", "ref": ref, "role": "user",
            "quote": excerpt["quote"], "status": "historical_dialogue_not_verified_fact",
        }]})
        if sum(len(m["content"]) for m in projected) <= BUDGET:
            report["semantic_context_projected"] = True
            # The caller stores the exact source version with dispatch.
            return projected, item
    return None

def verbatim(prompt):
    return _QUOTE.fullmatch(prompt.strip())


def verified_reply(db, owner, request, prompt, payload, dispatch):
    """Resolve bounded verbatim questions from the evidence available to this turn."""
    if not payload.get("ma_joint_context"):
        return None
    match = _QUOTE.fullmatch(prompt.strip())
    if not match:
        return None
    phrase = match[1]
    candidates = list(payload.get("ma_visible_versions", {}).items())
    supplemental = dispatch.get("ma_projection")
    if supplemental and supplemental["role"] == "user":
        candidates.append((supplemental["turn"], supplemental["digest"]))
    selection = db.execute(
        """SELECT e.payload FROM events e JOIN rebuild_turns t
        ON t.event=json_extract(e.payload,'$.chat_event') WHERE t.id=? AND e.actor=?
        AND e.topic='rebuild.ma.selection' AND json_extract(e.payload,'$.status')='projected'
        ORDER BY e.seq DESC LIMIT 1""",
        (request, owner),
    ).fetchone()
    if selection:
        selected = json.loads(selection[0])
        if selected.get("role") == "user" and selected.get("digest"):
            tid = selected["ref"].rsplit(":", 1)[0]
            body = ma_advisor._source(db, owner, tid, "user")
            start = selected.get("start", 0)
            if body and phrase in body[start : start + selected.get("length", 0)]:
                candidates.append((tid, selected["digest"]))
    for tid, digest in candidates:
        if tid == request:
            continue
        body = ma_advisor._source(db, owner, tid, "user")
        if (
            ma_learning.safe(body)
            and phrase in body
            and ma_advisor._digest(body) == digest
        ):
            return f"说过。你当时的原话中有“{phrase}”。"
    return "从本轮能核验的历史发言里，我无法确认你说过这句话。"

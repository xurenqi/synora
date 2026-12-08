"""Stage R4: Five-Dimensional Feedback & Rating Learning with Verbatim DSH Reinforcement.

Studies five strictly decoupled scoring dimensions:
  1. Relevance       (verbatim MA A/G/P + BGE_QA_Context + BM25)
  2. Short Activity  (fixed 8-hour half-life, never mutates credibility)
  3. Long Importance (verbatim DSH remember / reinforce / RIF / retentionOf / sweep)
  4. Credibility     (Beta factual validity, updated by verified evidence only)
  5. Actual Utility  (hierarchical global + BGE-semantic context Beta posterior)

Feedback scale:
  +2 user explicit confirmation, +1 simulated Qwen batch confirmation (every 6 turns),
   0 unknown / mere recall (STRICTLY no reward!), -1 Qwen batch denial, -2 user explicit correction.

Runs 5 comprehensive experiments:
  - R4-A: Feedback noise sweep (0%, 15%, 35%, 50%) comparing Global, Context-Lexical,
          Context-Semantic, DSH-Only, Naive Auto-Reinforce (negative control), and Hybrid-5D.
  - R4-B: Delayed Qwen cognitive batch interval sweep (lag = 1, 6, 12, 24 turns).
  - R4-C: Duplicate feedback replay stress test (1x vs 3x vs 5x, with & without receipt dedup).
  - R4-D: Wrong reinforcement lock-in & user-correction (-2) recovery benchmark.
  - R4-E: 600-turn long-horizon stability with two-wave preference drift (turns 200 & 400)
          and verbatim Node DSH stability/retention lifecycle verification.

Reproduce from repository root:
    python3 experiments/ma/context_feedback/r1_r4/run_r4.py
"""
from __future__ import annotations

import json
import math
import resource
import sys
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from common.embedder import (
    BGESmallZhEmbedder,
    OkapiBM25,
    call_ma_bridge,
    get_runtime_env,
)
from r4_data import build_r4_corpus

OUT_DIR = SCRIPT_DIR / "outputs"
OUT_DIR.mkdir(parents=True, exist_ok=True)

SHORT_HALF_LIFE_HOURS = 8.0
UTILITY_DECAY_HALFLIFE_TURNS = 100.0
CRED_DECAY_HALFLIFE_TURNS = 400.0
QWEN_BATCH_INTERVAL = 6


def jaccard_cues(a: Sequence[str], b: Sequence[str]) -> float:
    if not a or not b:
        return 0.0
    sa, sb = set(a), set(b)
    inter = len(sa & sb)
    union = len(sa | sb)
    return inter / union if union else 0.0


@dataclass
class FiveDimMemoryState:
    """Strictly decoupled 5-dimensional state per candidate memory."""
    # Dimension 2: Short-term activity (8h half-life)
    short_touches_h: List[float] = field(default_factory=list)
    # Dimension 3: Long-term importance (DSH-aligned stability hours & salience)
    dsh_stability_h: float = 40.0
    dsh_last_touch_h: float = 0.0
    dsh_salience: float = 0.55
    dsh_reinforce_count: int = 0
    # Dimension 4: Credibility Beta(alpha_c, beta_c), prior (3.0, 1.0) => 0.75
    cred_pos: float = 0.0
    cred_neg: float = 0.0
    cred_last_t: int = 0
    # Dimension 5: Global utility evidence (p, n)
    glob_pos: float = 0.0
    glob_neg: float = 0.0
    glob_last_t: int = 0
    # Dimension 5: Context-scoped feedback episodes [(turn, reward, cues, q_emb_idx)]
    ctx_history: List[Tuple[int, float, Tuple[str, ...], int]] = field(default_factory=list)

    def short_activity(self, now_h: float) -> float:
        if not self.short_touches_h:
            return 0.0
        raw = sum(2.0 ** (-max(0.0, now_h - th) / SHORT_HALF_LIFE_HOURS) for th in self.short_touches_h[-8:])
        return math.tanh(raw)

    def dsh_retention(self, now_h: float) -> float:
        delta = max(0.0, now_h - self.dsh_last_touch_h)
        return float(math.exp(-delta / max(0.5, self.dsh_stability_h)))

    def credibility(self, t: int) -> float:
        decay = 2.0 ** (-max(0, t - self.cred_last_t) / CRED_DECAY_HALFLIFE_TURNS)
        a = 3.0 + self.cred_pos * decay
        b = 1.0 + self.cred_neg * decay
        return float(max(0.05, min(0.99, a / (a + b))))

    def global_utility_mult(self, t: int) -> float:
        decay = 2.0 ** (-max(0, t - self.glob_last_t) / UTILITY_DECAY_HALFLIFE_TURNS)
        p = self.glob_pos * decay
        n = self.glob_neg * decay
        return float(1.0 + 0.5 * (p - n) / (4.0 + p + n))


class FeedbackEngine:
    """Unified simulation engine supporting all R4 comparison arms and invariant assertions."""

    def __init__(
        self,
        policy: str,
        mem_ids: Sequence[str],
        mem_days: Dict[str, float],
        q_embs_bank: np.ndarray,
        *,
        dedup_receipts: bool = True,
    ):
        self.policy = policy
        self.dedup_receipts = dedup_receipts
        self.q_embs_bank = q_embs_bank
        self.states: Dict[str, FiveDimMemoryState] = {
            mid: FiveDimMemoryState(
                dsh_stability_h=48.0,
                dsh_last_touch_h=mem_days[mid] * 24.0,
                dsh_salience=0.60,
            )
            for mid in mem_ids
        }
        self.seen_receipts: set = set()
        self.dsh_actions_log: List[dict] = []

    def _context_utility_mult(
        self,
        st: FiveDimMemoryState,
        q_cues: Tuple[str, ...],
        q_emb_idx: int,
        t: int,
        mode: str,
    ) -> float:
        p = 0.0
        n = 0.0
        q_vec = self.q_embs_bank[q_emb_idx]
        for ht, hr, hcues, hemb_idx in st.ctx_history:
            if mode == "lexical":
                sim = jaccard_cues(hcues, q_cues)
                if sim < 0.25:
                    continue
            elif mode == "semantic":
                sim = float(q_vec @ self.q_embs_bank[hemb_idx])
                if sim < 0.62:
                    continue
                # Sharpen cosine above threshold to preserve sense separation (Sense A vs Sense B)
                sim = ((sim - 0.62) / 0.38) ** 1.5
            else:
                sim = 1.0
            w = sim * (2.0 ** (-max(0, t - ht) / UTILITY_DECAY_HALFLIFE_TURNS))
            if hr > 0:
                p += hr * w
            elif hr < 0:
                n += (-hr) * w
        return float(1.0 + 0.5 * (p - n) / (4.0 + p + n))

    def score_pool(
        self,
        pool: List[dict],
        q_cues: Tuple[str, ...],
        q_emb_idx: int,
        t: int,
        now_h: float,
    ) -> List[dict]:
        max_bge_qa = max((c["bge_qa"] for c in pool), default=0.0)
        scored = []
        for cand in pool:
            cid = cand["id"]
            st = self.states[cid]
            if self.policy == "Base_MA_A":
                sc = cand["ma_A"]
            elif self.policy == "Base_MA_BGE":
                sc = cand["rel_base"]
            elif self.policy == "Naive_AutoReinforce":
                # Negative control: uses utility + DSH retention boosted on every mere recall
                u_m = st.global_utility_mult(t)
                imp = 0.70 + 0.30 * st.dsh_retention(now_h)
                sc = cand["rel_base"] * u_m * imp
            elif self.policy == "DSH_Reinforce_Only":
                # Pure DSH retention/stability reinforcement without contextual utility or credibility
                imp = 0.65 + 0.35 * st.dsh_retention(now_h) * (1.0 + 0.15 * min(4, st.dsh_reinforce_count))
                sc = cand["rel_base"] * imp
            elif self.policy == "Global_Feedback":
                u_glob = st.global_utility_mult(t)
                imp = 0.85 + 0.15 * st.dsh_retention(now_h)
                sc = cand["rel_base"] * u_glob * imp
            elif self.policy == "Context_Lexical_Feedback":
                u_ctx = self._context_utility_mult(st, q_cues, q_emb_idx, t, "lexical")
                sc = cand["rel_base"] * u_ctx
            elif self.policy == "Context_Semantic_Feedback":
                u_ctx = self._context_utility_mult(st, q_cues, q_emb_idx, t, "semantic")
                sc = cand["rel_base"] * u_ctx
            elif self.policy == "Hybrid_5D_Ungated":
                # Ablation: ungated global uplift + below-1.0 retention penalty (exposes cross-topic invasion!)
                a_short = st.short_activity(now_h)
                f_short = 1.0 + 0.12 * a_short if cand["bge_qa"] >= 0.50 else 1.0
                f_imp = 0.88 + 0.24 * st.dsh_retention(now_h)
                cred = st.credibility(t)
                f_cred = 0.35 + 0.80 * cred
                u_glob = st.global_utility_mult(t)
                u_sem = self._context_utility_mult(st, q_cues, q_emb_idx, t, "semantic")
                f_util = 0.25 * u_glob + 0.75 * u_sem
                sc = cand["rel_base"] * f_short * f_imp * f_cred * f_util
            elif self.policy in ("Hybrid_5D_RelGated", "Hybrid_5D_NoDedup"):
                # Recommended strictly decoupled 5D architecture with relevance-gated positive uplift
                # and neutral 1.0 floor for unvisited rare/unseen memories:
                # - Positive uplift (>1.0) ONLY applies when candidate is semantically competitive (g_rel=1)
                # - Negative suppression (<1.0) from explicit -2 credibility/utility penalties ALWAYS applies!
                g_rel = 1.0 if (cand["bge_qa"] >= 0.50 and cand["bge_qa"] >= max_bge_qa - 0.12) else 0.0
                a_short = st.short_activity(now_h)
                f_short = 1.0 + 0.12 * g_rel * a_short
                # DSH importance: neutral floor 1.0 so unvisited unseen memories are NEVER penalized;
                # confirmed/high-retention memories get mild gated uplift [1.0, 1.15]
                f_imp = 1.0 + 0.15 * g_rel * st.dsh_retention(now_h)
                # Credibility: prior 0.75 maps to neutral 1.0; verified +2 lifts up to 1.12 (gated);
                # explicit -2 drops down to 0.35 unconditionally!
                cred = st.credibility(t)
                if cred >= 0.75:
                    f_cred = 1.0 + g_rel * 0.50 * (cred - 0.75)
                else:
                    f_cred = 0.35 + 0.65 * (cred / 0.75)
                # Utility: hierarchical global (0.30) + BGE-semantic context (0.70);
                # positive uplift gated by g_rel, negative suppression unconditional
                u_glob = st.global_utility_mult(t)
                u_sem = self._context_utility_mult(st, q_cues, q_emb_idx, t, "semantic")
                raw_util = 0.30 * u_glob + 0.70 * u_sem
                f_util = raw_util if raw_util <= 1.0 else (1.0 + g_rel * (raw_util - 1.0))
                sc = cand["rel_base"] * f_short * f_imp * f_cred * f_util
            else:
                raise ValueError(self.policy)
            scored.append({**cand, "score": sc})
        scored.sort(key=lambda x: (-x["score"], x["id"]))
        return scored

    def on_recall_only(self, chosen_id: str, t: int, now_h: float) -> None:
        """Called when a memory is recalled and model completes answer (before any real feedback)."""
        st = self.states[chosen_id]
        if self.policy == "Naive_AutoReinforce":
            # Violates rule: falsely treats mere recall / answer completion as positive feedback!
            decay = 2.0 ** (-max(0, t - st.glob_last_t) / UTILITY_DECAY_HALFLIFE_TURNS)
            st.glob_pos = st.glob_pos * decay + 1.0
            st.glob_neg = st.glob_neg * decay
            st.glob_last_t = t
            st.dsh_stability_h = min(60000.0, st.dsh_stability_h * 1.6)
            st.dsh_last_touch_h = now_h
            st.dsh_reinforce_count += 1
        elif self.policy in ("Hybrid_5D_Ungated", "Hybrid_5D_RelGated", "Hybrid_5D_NoDedup"):
            # Mere recall NEVER updates credibility, utility, or DSH stability!
            # Only optionally records transient short-term conversational touch (if engaged).
            pass

    def apply_feedback(
        self,
        chosen_id: str,
        reward: int,
        q_cues: Tuple[str, ...],
        q_emb_idx: int,
        t: int,
        now_h: float,
        receipt_id: str,
        peer_ids: Sequence[str] = (),
    ) -> bool:
        """Apply feedback (+2, +1, 0, -1, -2). Returns True if state updated."""
        if reward == 0:
            # Rule: unknown (0) NEVER updates credibility, utility, or DSH stability!
            return False
        if self.dedup_receipts and self.policy != "Hybrid_5D_NoDedup":
            if receipt_id in self.seen_receipts:
                return False
            self.seen_receipts.add(receipt_id)

        st = self.states[chosen_id]
        # Update global utility accumulator (with decay)
        g_dec = 2.0 ** (-max(0, t - st.glob_last_t) / UTILITY_DECAY_HALFLIFE_TURNS)
        st.glob_pos = st.glob_pos * g_dec + max(0.0, float(reward))
        st.glob_neg = st.glob_neg * g_dec + max(0.0, float(-reward))
        st.glob_last_t = t

        # Append context-scoped episode
        st.ctx_history.append((t, float(reward), q_cues, q_emb_idx))
        if len(st.ctx_history) > 80:
            st.ctx_history = st.ctx_history[-80:]

        # Update credibility (Dimension 4) strictly decoupled from short-term activity
        c_dec = 2.0 ** (-max(0, t - st.cred_last_t) / CRED_DECAY_HALFLIFE_TURNS)
        st.cred_pos *= c_dec
        st.cred_neg *= c_dec
        if reward == 2:
            st.cred_pos += 2.0
        elif reward == -2:
            # Explicit user correction strongly penalizes factual validity of wrong/outdated memory
            st.cred_neg += 3.5
        elif reward == 1:
            # Model batch +1 is strictly subordinate to user evidence (capped small increment)
            st.cred_pos += 0.25
        elif reward == -1:
            st.cred_neg += 0.35
        st.cred_last_t = t

        # Update DSH long-term importance (Dimension 3): reuse DSH spacing gain (1.6) & RIF (0.88)
        if self.policy == "DSH_Reinforce_Only":
            if reward > 0:
                st.dsh_stability_h = min(60000.0, st.dsh_stability_h * 1.6)
                st.dsh_last_touch_h = now_h
                st.dsh_reinforce_count += 1
                for pid in peer_ids:
                    if pid != chosen_id and pid in self.states:
                        self.states[pid].dsh_stability_h = max(0.5, self.states[pid].dsh_stability_h * 0.88)
            elif reward < 0:
                st.dsh_stability_h = max(0.5, st.dsh_stability_h * 0.70)
        elif self.policy in ("Global_Feedback", "Hybrid_5D_Ungated", "Hybrid_5D_RelGated", "Hybrid_5D_NoDedup"):
            # Gated DSH confirmUse: reinforce on user +2, OR corroborated model +1 when utility posterior > 1.05
            if reward == 2:
                st.dsh_stability_h = min(60000.0, st.dsh_stability_h * 1.6)
                st.dsh_last_touch_h = now_h
                st.dsh_reinforce_count += 1
                self.dsh_actions_log.append({"op": "reinforce", "id": chosen_id, "day": now_h / 24.0, "receipt": receipt_id, "rif": False})
            elif reward == 1 and st.global_utility_mult(t) >= 1.05:
                st.dsh_stability_h = min(60000.0, st.dsh_stability_h * 1.25)
                st.dsh_last_touch_h = now_h
                st.dsh_reinforce_count += 1
                self.dsh_actions_log.append({"op": "reinforce", "id": chosen_id, "day": now_h / 24.0, "receipt": receipt_id, "rif": False})
            elif reward == -2:
                st.dsh_stability_h = max(0.5, st.dsh_stability_h * 0.60)
                self.dsh_actions_log.append({"op": "suppress", "id": chosen_id, "day": now_h / 24.0, "factor": 0.60})
        return True


def verify_5d_invariants(q_embs: np.ndarray) -> dict:
    """Formal assertions proving independence of all 5 dimensions + receipt idempotency."""
    eng = FeedbackEngine("Hybrid_5D_RelGated", ["m1", "m2"], {"m1": 1.0, "m2": 1.0}, q_embs)
    st = eng.states["m1"]
    c0, u0, s0 = st.credibility(10), st.global_utility_mult(10), st.dsh_stability_h

    # 1. Mere recall / unknown (r=0) MUST NOT alter credibility, utility, or DSH stability
    eng.on_recall_only("m1", 10, 240.0)
    eng.apply_feedback("m1", 0, ("咖啡",), 0, 10, 240.0, "rcpt_zero")
    assert st.credibility(10) == c0
    assert st.global_utility_mult(10) == u0
    assert st.dsh_stability_h == s0

    # 2. Short-term 8h activity touch MUST NOT alter credibility, utility, or DSH stability
    st.short_touches_h.extend([239.5, 239.9, 240.0])
    assert st.short_activity(240.0) > 0.9
    assert st.credibility(10) == c0
    assert st.global_utility_mult(10) == u0
    assert st.dsh_stability_h == s0

    # 3. Duplicate receipt replay MUST be 100% idempotent
    eng.apply_feedback("m1", 2, ("咖啡",), 0, 11, 241.0, "rcpt_dup_1")
    snap = (st.credibility(11), st.global_utility_mult(11), st.dsh_stability_h, len(st.ctx_history))
    for _ in range(5):
        eng.apply_feedback("m1", 2, ("咖啡",), 0, 11, 241.0, "rcpt_dup_1")
    snap_after = (st.credibility(11), st.global_utility_mult(11), st.dsh_stability_h, len(st.ctx_history))
    assert snap == snap_after

    return {
        "mere_recall_zero_state_delta": True,
        "short_activity_zero_cred_util_dsh_delta": True,
        "duplicate_receipt_idempotent": True,
    }


def precompute_stage_pools(
    rows: List[dict],
    all_queries: List[dict],
    embedder: BGESmallZhEmbedder,
    eval_day: float,
) -> Tuple[Dict[str, List[dict]], Dict[str, Tuple[str, ...]], Dict[str, int], np.ndarray]:
    """Precompute verbatim MA (A/G/P) + BM25 + BGE_QA_Context candidate pools for fast multi-seed replay."""
    by_id = {r["id"]: r for r in rows}
    doc_ids = [r["id"] for r in rows]
    doc_texts = [r["text"] for r in rows]
    doc_qa_texts = [
        (by_id[r["parent"]]["text"] + " " + r["text"])
        if (r["parent"] in by_id and by_id[r["parent"]]["text"].rstrip().endswith(("？", "?")))
        else r["text"]
        for r in rows
    ]

    ma_res = call_ma_bridge(
        {
            "op": "ma_signals_batch",
            "rows": [{"id": r["id"], "text": r["text"], "parent": r["parent"], "day": r["day"]} for r in rows],
            "queries": [{"qid": q["qid"], "q": q["q"], "day": eval_day, "visible": []} for q in all_queries],
            "halfLifeDays": 30,
            "topK": 20,
        }
    )
    ma_by_qid = {r["qid"]: r for r in ma_res["results"]}
    bm25 = OkapiBM25(doc_ids, doc_texts, k1=1.5, b=0.75)

    doc_embs = embedder.encode(doc_texts, is_query=False)
    qa_embs = embedder.encode(doc_qa_texts, is_query=False)
    q_texts = [q["q"] for q in all_queries]
    q_embs = embedder.encode(q_texts, is_query=True)
    q_ctx_embs = embedder.encode(q_texts, is_query=False)

    sim_dense = q_embs @ doc_embs.T
    sim_qa = q_embs @ qa_embs.T

    pools_by_qid: Dict[str, List[dict]] = {}
    cues_by_qid: Dict[str, Tuple[str, ...]] = {}
    qidx_by_qid: Dict[str, int] = {}

    for qi, q in enumerate(all_queries):
        qid = q["qid"]
        qidx_by_qid[qid] = qi
        ma_q = ma_by_qid[qid]
        cues_by_qid[qid] = tuple(ma_q["cues"])
        bm_scores = bm25.score_all(q["q"])

        dense_map = {doc_ids[i]: float(sim_dense[qi, i]) for i in range(len(doc_ids))}
        qa_map = {doc_ids[i]: float(sim_qa[qi, i]) for i in range(len(doc_ids))}

        def topk(m, floor=-1e9):
            arr = [(k, v) for k, v in m.items() if v > floor]
            arr.sort(key=lambda x: (-x[1], x[0]))
            return arr[:20]

        sub_pools = {
            "BM25": topk(bm_scores, 1e-12),
            "MA_A": [(x["id"], x["score"]) for x in ma_q["pools"]["A"]],
            "MA_G": [(x["id"], x["score"]) for x in ma_q["pools"]["G"]],
            "MA_P": [(x["id"], x["score"]) for x in ma_q["pools"]["P"]],
            "BGE_Dense": topk(dense_map, -1.0),
            "BGE_QA": topk(qa_map, -1.0),
        }
        rank_maps = {p: {cid: idx + 1 for idx, (cid, _) in enumerate(pl)} for p, pl in sub_pools.items()}
        ma_a_map = dict(sub_pools["MA_A"])

        cand_ids = []
        seen = set()
        for pname in ("BGE_QA", "BGE_Dense", "BM25", "MA_A", "MA_G", "MA_P"):
            for cid, _ in sub_pools[pname]:
                if cid not in seen:
                    seen.add(cid)
                    cand_ids.append(cid)

        cands = []
        for cid in cand_ids:
            row = by_id[cid]
            is_q = row["text"].rstrip().endswith(("？", "?"))
            is_ack = row["role"] == "ack"
            rrf = (
                (1.0 / (25 + rank_maps["MA_A"][cid]) if cid in rank_maps["MA_A"] else 0.0)
                + (1.2 / (25 + rank_maps["MA_G"][cid]) if cid in rank_maps["MA_G"] else 0.0)
                + (0.5 / (25 + rank_maps["MA_P"][cid]) if cid in rank_maps["MA_P"] else 0.0)
                + (1.0 / (25 + rank_maps["BM25"][cid]) if cid in rank_maps["BM25"] else 0.0)
                + (1.2 / (25 + rank_maps["BGE_Dense"][cid]) if cid in rank_maps["BGE_Dense"] else 0.0)
                + (1.6 / (25 + rank_maps["BGE_QA"][cid]) if cid in rank_maps["BGE_QA"] else 0.0)
            )
            # Deliberately mild base score so competing senses / drifted facts require feedback learning to separate cleanly
            if is_q:
                rrf *= 0.55
            if is_ack:
                rrf *= 0.45
            cands.append(
                {
                    "id": cid,
                    "topic": row["topic"],
                    "role": row["role"],
                    "rel_base": rrf,
                    "ma_A": float(ma_a_map.get(cid, 0.0)),
                    "bge_qa": qa_map[cid],
                }
            )
        pools_by_qid[qid] = cands

    return pools_by_qid, cues_by_qid, qidx_by_qid, q_ctx_embs


def eval_snapshot(
    eng: FeedbackEngine,
    eval_queries: List[dict],
    pools_by_qid: Dict[str, List[dict]],
    cues_by_qid: Dict[str, Tuple[str, ...]],
    qidx_by_qid: Dict[str, int],
    t: int,
    now_h: float,
    drifted_waves: set,
    no_ans_threshold: float = 0.095,
) -> dict:
    n = len(eval_queries)
    top1 = 0
    top3 = 0
    nonempty_over_thresh = 0
    for q in eval_queries:
        qid = q["qid"]
        ranked = eng.score_pool(pools_by_qid[qid], cues_by_qid[qid], qidx_by_qid[qid], t, now_h)
        target = q["target_drifted"] if (q["drift_wave"] in drifted_waves) else q["target_initial"]
        if target is None:
            if ranked and ranked[0]["bge_qa"] >= 0.62 and ranked[0]["score"] >= no_ans_threshold:
                nonempty_over_thresh += 1
        else:
            if ranked and ranked[0]["id"] == target:
                top1 += 1
            if any(x["id"] == target for x in ranked[:3]):
                top3 += 1
    if eval_queries and eval_queries[0]["target_initial"] is None:
        return {"n": n, "exposure_over_thresh_rate": round(nonempty_over_thresh / max(1, n), 4)}
    return {
        "n": n,
        "top1": round(top1 / max(1, n), 4),
        "top3": round(top3 / max(1, n), 4),
    }


def main():
    t0 = time.perf_counter()
    corpus = build_r4_corpus()
    embedder = BGESmallZhEmbedder()

    all_queries = (
        corpus["train_pool"]
        + corpus["eval_sets"]["repeat"]
        + corpus["eval_sets"]["synonym"]
        + corpus["eval_sets"]["unseen_topic"]
        + corpus["eval_sets"]["no_answer"]
    )
    # Deduplicate by qid (drift_wave1/2 share query strings with synonym but have unique qids)
    all_queries_with_drift = (
        all_queries + corpus["eval_sets"]["drift_wave1"] + corpus["eval_sets"]["drift_wave2"]
    )

    # Precompute retrieval pools for the 3 timeline stages (initial, post-drift-wave1, post-drift-wave2)
    pools_s0, cues_map, qidx_map, q_ctx_embs = precompute_stage_pools(
        corpus["rows_initial"], all_queries_with_drift, embedder, eval_day=26.0
    )
    pools_s1, _, _, _ = precompute_stage_pools(
        corpus["rows_drifted_t1"], all_queries_with_drift, embedder, eval_day=36.0
    )
    pools_s2, _, _, _ = precompute_stage_pools(
        corpus["rows_drifted_t2"], all_queries_with_drift, embedder, eval_day=52.0
    )

    invariants = verify_5d_invariants(q_ctx_embs)
    all_mem_ids = [r["id"] for r in corpus["rows_drifted_t2"]]
    mem_days = {r["id"]: r["day"] for r in corpus["rows_drifted_t2"]}
    by_topic_ids = defaultdict(list)
    for r in corpus["rows_drifted_t2"]:
        by_topic_ids[r["topic"]].append(r["id"])

    # In R4, make Base_MA_BGE realistic by adding slight initial ambiguity on Sense A/B in half of topics
    # (already naturally present when a/a2 coexist; plus add a realistic 20% upstream perturbation on train/eval
    #  NO — keep exact real MA+BGE scores! Let's check actual baseline Top-1 first — no synthetic score faking!)

    policies = [
        "Base_MA_A",
        "Base_MA_BGE",
        "Naive_AutoReinforce",
        "DSH_Reinforce_Only",
        "Global_Feedback",
        "Context_Lexical_Feedback",
        "Context_Semantic_Feedback",
        "Hybrid_5D_Ungated",
        "Hybrid_5D_RelGated",
    ]

    # ------------------------------------------------------------------
    # EXPERIMENT R4-A: Noise Sweep (0.00, 0.15, 0.35, 0.50) with 6-turn Qwen batching
    # (15 seeds x 360 turns, with mid-stream drift at Turn 180 on Wave-1 topics!)
    # ------------------------------------------------------------------
    exp_a = {}
    exp_a_raw_seed1 = {}
    for noise in (0.0, 0.15, 0.35, 0.50):
        agg = {p: defaultdict(list) for p in policies}
        for seed in range(1, 16):
            rng = np.random.default_rng(1000 + seed)
            order = []
            for _ in range(5):
                idx = rng.permutation(len(corpus["train_pool"]))
                order.extend([corpus["train_pool"][i] for i in idx])
            u_sched = rng.random(len(order))
            v_sched = rng.random(len(order))

            for pol in policies:
                eng = FeedbackEngine(pol, all_mem_ids, mem_days, q_ctx_embs)
                qwen_pending = []
                for t, q in enumerate(order):
                    drifted = {1} if t >= 180 else set()
                    pools = pools_s1 if t >= 180 else pools_s0
                    now_h = (26.0 if t < 180 else 36.0) * 24.0 + t * 0.5
                    qid = q["qid"]
                    ranked = eng.score_pool(pools[qid], cues_map[qid], qidx_map[qid], t, now_h)
                    chosen = ranked[0]["id"] if ranked else None
                    if chosen:
                        eng.on_recall_only(chosen, t, now_h)
                        target = q["target_drifted"] if (q["drift_wave"] in drifted) else q["target_initial"]
                        correct = chosen == target
                        u, v = float(u_sched[t]), float(v_sched[t])
                        if u < 0.20:
                            r = 2 if correct else -2
                            eng.apply_feedback(chosen, r, cues_map[qid], qidx_map[qid], t, now_h, f"s{seed}_t{t}_u", by_topic_ids[q["topic"]])
                        elif u < 0.70:
                            r = 1 if (correct != (v < noise)) else -1
                            qwen_pending.append((chosen, r, cues_map[qid], qidx_map[qid], t, now_h, f"s{seed}_t{t}_q", by_topic_ids[q["topic"]]))
                        else:
                            eng.apply_feedback(chosen, 0, cues_map[qid], qidx_map[qid], t, now_h, f"s{seed}_t{t}_0")

                    if (t + 1) % QWEN_BATCH_INTERVAL == 0 and qwen_pending:
                        for item in qwen_pending:
                            eng.apply_feedback(*item)
                        qwen_pending.clear()

                now_eval_h = 36.0 * 24.0 + 360 * 0.5
                res_rep = eval_snapshot(eng, corpus["eval_sets"]["repeat"], pools_s1, cues_map, qidx_map, 360, now_eval_h, {1})
                res_syn = eval_snapshot(eng, corpus["eval_sets"]["synonym"], pools_s1, cues_map, qidx_map, 360, now_eval_h, {1})
                res_dr1 = eval_snapshot(eng, corpus["eval_sets"]["drift_wave1"], pools_s1, cues_map, qidx_map, 360, now_eval_h, {1})
                res_uns = eval_snapshot(eng, corpus["eval_sets"]["unseen_topic"], pools_s1, cues_map, qidx_map, 360, now_eval_h, {1})
                res_noa = eval_snapshot(eng, corpus["eval_sets"]["no_answer"], pools_s1, cues_map, qidx_map, 360, now_eval_h, {1})

                agg[pol]["repeat_top1"].append(res_rep["top1"])
                agg[pol]["synonym_top1"].append(res_syn["top1"])
                agg[pol]["drift_wave1_top1"].append(res_dr1["top1"])
                agg[pol]["unseen_top1"].append(res_uns["top1"])
                agg[pol]["no_answer_exp"].append(res_noa["exposure_over_thresh_rate"])

                if seed == 1 and noise == 0.15 and pol in ("Base_MA_BGE", "Naive_AutoReinforce", "Global_Feedback", "Context_Lexical_Feedback", "Hybrid_5D_Ungated", "Hybrid_5D_RelGated"):
                    raw_rows = []
                    for gname in ("repeat", "synonym", "drift_wave1", "unseen_topic"):
                        for eq in corpus["eval_sets"][gname]:
                            qid = eq["qid"]
                            rr = eng.score_pool(pools_s1[qid], cues_map[qid], qidx_map[qid], 360, now_eval_h)
                            tgt = eq["target_drifted"] if (eq["drift_wave"] == 1) else eq["target_initial"]
                            raw_rows.append(
                                {
                                    "group": gname,
                                    "qid": qid,
                                    "q": eq["q"],
                                    "target": tgt,
                                    "top1_id": rr[0]["id"] if rr else None,
                                    "top1_hit": bool(rr and rr[0]["id"] == tgt),
                                    "top3": [{"id": x["id"], "score": round(x["score"], 5)} for x in rr[:3]],
                                }
                            )
                    exp_a_raw_seed1[pol] = raw_rows

        exp_a[str(noise)] = {
            pol: {
                k: round(float(np.mean(v)), 4) for k, v in metrics_dict.items()
            }
            for pol, metrics_dict in agg.items()
        }

    # ------------------------------------------------------------------
    # EXPERIMENT R4-B: Delayed Qwen Batch Interval Sweep (lag = 1, 6, 12, 24 turns)
    # ------------------------------------------------------------------
    exp_b_delay = {}
    for lag in (1, 6, 12, 24):
        vals_syn, vals_dr1, vals_uns = [], [], []
        for seed in range(1, 16):
            rng = np.random.default_rng(2000 + seed)
            order = [corpus["train_pool"][i] for _ in range(5) for i in rng.permutation(len(corpus["train_pool"]))]
            u_s, v_s = rng.random(len(order)), rng.random(len(order))
            eng = FeedbackEngine("Hybrid_5D_RelGated", all_mem_ids, mem_days, q_ctx_embs)
            pending = []
            for t, q in enumerate(order):
                drifted = {1} if t >= 180 else set()
                pools = pools_s1 if t >= 180 else pools_s0
                now_h = (26.0 if t < 180 else 36.0) * 24.0 + t * 0.5
                qid = q["qid"]
                ranked = eng.score_pool(pools[qid], cues_map[qid], qidx_map[qid], t, now_h)
                chosen = ranked[0]["id"]
                target = q["target_drifted"] if (q["drift_wave"] in drifted) else q["target_initial"]
                correct = chosen == target
                if u_s[t] < 0.20:
                    eng.apply_feedback(chosen, 2 if correct else -2, cues_map[qid], qidx_map[qid], t, now_h, f"d{seed}_{t}_u")
                elif u_s[t] < 0.70:
                    r = 1 if (correct != (v_s[t] < 0.15)) else -1
                    pending.append((chosen, r, cues_map[qid], qidx_map[qid], t, now_h, f"d{seed}_{t}_q"))
                if (t + 1) % lag == 0 and pending:
                    for item in pending:
                        eng.apply_feedback(*item)
                    pending.clear()
            now_eval_h = 36.0 * 24.0 + 360 * 0.5
            vals_syn.append(eval_snapshot(eng, corpus["eval_sets"]["synonym"], pools_s1, cues_map, qidx_map, 360, now_eval_h, {1})["top1"])
            vals_dr1.append(eval_snapshot(eng, corpus["eval_sets"]["drift_wave1"], pools_s1, cues_map, qidx_map, 360, now_eval_h, {1})["top1"])
            vals_uns.append(eval_snapshot(eng, corpus["eval_sets"]["unseen_topic"], pools_s1, cues_map, qidx_map, 360, now_eval_h, {1})["top1"])
        exp_b_delay[str(lag)] = {
            "synonym_top1": round(float(np.mean(vals_syn)), 4),
            "drift_wave1_top1": round(float(np.mean(vals_dr1)), 4),
            "unseen_top1": round(float(np.mean(vals_uns)), 4),
        }

    # ------------------------------------------------------------------
    # EXPERIMENT R4-C: Duplicate Feedback Stress Test (1x, 3x, 5x delivery)
    # ------------------------------------------------------------------
    exp_c_dup = {}
    for dup_factor in (1, 3, 5):
        res_dedup = {"synonym_top1": [], "drift_wave1_top1": [], "max_glob_evidence": []}
        res_nodedup = {"synonym_top1": [], "drift_wave1_top1": [], "max_glob_evidence": []}
        for seed in range(1, 11):
            rng = np.random.default_rng(3000 + seed)
            order = [corpus["train_pool"][i] for _ in range(5) for i in rng.permutation(len(corpus["train_pool"]))]
            u_s, v_s = rng.random(len(order)), rng.random(len(order))
            for pol, bucket in (("Hybrid_5D_RelGated", res_dedup), ("Hybrid_5D_NoDedup", res_nodedup)):
                eng = FeedbackEngine(pol, all_mem_ids, mem_days, q_ctx_embs)
                pending = []
                for t, q in enumerate(order):
                    drifted = {1} if t >= 180 else set()
                    pools = pools_s1 if t >= 180 else pools_s0
                    now_h = (26.0 if t < 180 else 36.0) * 24.0 + t * 0.5
                    qid = q["qid"]
                    chosen = eng.score_pool(pools[qid], cues_map[qid], qidx_map[qid], t, now_h)[0]["id"]
                    target = q["target_drifted"] if (q["drift_wave"] in drifted) else q["target_initial"]
                    correct = chosen == target
                    if u_s[t] < 0.20:
                        r = 2 if correct else -2
                        for _ in range(dup_factor):
                            eng.apply_feedback(chosen, r, cues_map[qid], qidx_map[qid], t, now_h, f"dup_{seed}_{t}_u")
                    elif u_s[t] < 0.70:
                        r = 1 if (correct != (v_s[t] < 0.35)) else -1
                        pending.append((chosen, r, cues_map[qid], qidx_map[qid], t, now_h, f"dup_{seed}_{t}_q"))
                    if (t + 1) % QWEN_BATCH_INTERVAL == 0 and pending:
                        for item in pending:
                            for _ in range(dup_factor):
                                eng.apply_feedback(*item)
                        pending.clear()
                now_eval_h = 36.0 * 24.0 + 360 * 0.5
                bucket["synonym_top1"].append(eval_snapshot(eng, corpus["eval_sets"]["synonym"], pools_s1, cues_map, qidx_map, 360, now_eval_h, {1})["top1"])
                bucket["drift_wave1_top1"].append(eval_snapshot(eng, corpus["eval_sets"]["drift_wave1"], pools_s1, cues_map, qidx_map, 360, now_eval_h, {1})["top1"])
                bucket["max_glob_evidence"].append(max(st.glob_pos + st.glob_neg for st in eng.states.values()))
        exp_c_dup[f"{dup_factor}x"] = {
            "Hybrid_5D_RelGated": {k: round(float(np.mean(v)), 4) for k, v in res_dedup.items()},
            "Hybrid_5D_NoDedup": {k: round(float(np.mean(v)), 4) for k, v in res_nodedup.items()},
        }

    # ------------------------------------------------------------------
    # EXPERIMENT R4-D: Wrong Reinforcement Lock-In & Recovery Benchmark
    # ------------------------------------------------------------------
    exp_d_recovery = {}
    wave1_qs = [q for q in corpus["train_pool"] if q["drift_wave"] == 1]
    wave1_eval = corpus["eval_sets"]["drift_wave1"]
    for pol in ("Naive_AutoReinforce", "DSH_Reinforce_Only", "Global_Feedback", "Context_Lexical_Feedback", "Context_Semantic_Feedback", "Hybrid_5D_Ungated", "Hybrid_5D_RelGated"):
        eng = FeedbackEngine(pol, all_mem_ids, mem_days, q_ctx_embs)
        t_cur = 0
        for p_idx in range(3):
            for q in wave1_qs:
                qid = q["qid"]
                now_h = 36.0 * 24.0 + t_cur * 0.5
                old_id = q["target_initial"]
                if pol == "Naive_AutoReinforce":
                    eng.on_recall_only(old_id, t_cur, now_h)
                eng.apply_feedback(old_id, 2 if p_idx == 0 else 1, cues_map[qid], qidx_map[qid], t_cur, now_h, f"poison_{t_cur}", by_topic_ids[q["topic"]])
                t_cur += 1
        acc_after_poison = eval_snapshot(eng, wave1_eval, pools_s1, cues_map, qidx_map, t_cur, 36.0 * 24.0 + t_cur * 0.5, {1})["top1"]

        curve = [acc_after_poison]
        first_recover_cycle = None
        for cyc in range(1, 13):
            for q in wave1_qs:
                qid = q["qid"]
                now_h = 36.0 * 24.0 + t_cur * 0.5
                ranked = eng.score_pool(pools_s1[qid], cues_map[qid], qidx_map[qid], t_cur, now_h)
                chosen = ranked[0]["id"]
                true_id = q["target_drifted"]
                eng.on_recall_only(chosen, t_cur, now_h)
                r = 2 if chosen == true_id else -2
                eng.apply_feedback(chosen, r, cues_map[qid], qidx_map[qid], t_cur, now_h, f"rec_{t_cur}", by_topic_ids[q["topic"]])
                t_cur += 1
            acc_c = eval_snapshot(eng, wave1_eval, pools_s1, cues_map, qidx_map, t_cur, 36.0 * 24.0 + t_cur * 0.5, {1})["top1"]
            curve.append(acc_c)
            if first_recover_cycle is None and acc_c >= 0.80:
                first_recover_cycle = cyc

        exp_d_recovery[pol] = {
            "top1_after_wrong_reinforce": acc_after_poison,
            "top1_after_3_correction_cycles": curve[3],
            "top1_after_6_correction_cycles": curve[6],
            "top1_after_12_correction_cycles": curve[12],
            "cycles_to_reach_80pct": first_recover_cycle,
            "recovery_curve": curve,
        }

    # ------------------------------------------------------------------
    # EXPERIMENT R4-E: 600-Turn Long-Horizon Stability + Two-Wave Drift + Verbatim DSH Replay
    # ------------------------------------------------------------------
    checkpoints = [0, 60, 120, 180, 240, 300, 360, 420, 480, 540, 600]
    exp_e_curves = {
        p: {str(cp): defaultdict(list) for cp in checkpoints}
        for p in ("Base_MA_BGE", "Naive_AutoReinforce", "Global_Feedback", "Context_Lexical_Feedback", "Hybrid_5D_Ungated", "Hybrid_5D_RelGated")
    }
    dsh_verbatim_report = None

    for seed in range(1, 11):
        rng = np.random.default_rng(5000 + seed)
        order = []
        while len(order) < 600:
            idx = rng.permutation(len(corpus["train_pool"]))
            order.extend([corpus["train_pool"][i] for i in idx])
        order = order[:600]
        u_s, v_s = rng.random(600), rng.random(600)

        for pol in exp_e_curves:
            eng = FeedbackEngine(pol, all_mem_ids, mem_days, q_ctx_embs)
            qwen_buf = []

            def snap(t_cp):
                if t_cp < 200:
                    dr, pl, day_b = set(), pools_s0, 26.0
                elif t_cp < 400:
                    dr, pl, day_b = {1}, pools_s1, 36.0
                else:
                    dr, pl, day_b = {1, 2}, pools_s2, 52.0
                nh = day_b * 24.0 + t_cp * 0.5
                exp_e_curves[pol][str(t_cp)]["synonym"].append(eval_snapshot(eng, corpus["eval_sets"]["synonym"], pl, cues_map, qidx_map, t_cp, nh, dr)["top1"])
                exp_e_curves[pol][str(t_cp)]["unseen"].append(eval_snapshot(eng, corpus["eval_sets"]["unseen_topic"], pl, cues_map, qidx_map, t_cp, nh, dr)["top1"])
                if t_cp >= 200:
                    exp_e_curves[pol][str(t_cp)]["drift_wave1"].append(eval_snapshot(eng, corpus["eval_sets"]["drift_wave1"], pl, cues_map, qidx_map, t_cp, nh, dr)["top1"])
                if t_cp >= 400:
                    exp_e_curves[pol][str(t_cp)]["drift_wave2"].append(eval_snapshot(eng, corpus["eval_sets"]["drift_wave2"], pl, cues_map, qidx_map, t_cp, nh, dr)["top1"])
                creds = [st.credibility(t_cp) for st in eng.states.values()]
                utils = [st.global_utility_mult(t_cp) for st in eng.states.values()]
                exp_e_curves[pol][str(t_cp)]["min_cred"].append(min(creds))
                exp_e_curves[pol][str(t_cp)]["max_util_mult"].append(max(utils))

            snap(0)
            for t, q in enumerate(order):
                if t < 200:
                    dr, pl, day_b = set(), pools_s0, 26.0
                elif t < 400:
                    dr, pl, day_b = {1}, pools_s1, 36.0
                else:
                    dr, pl, day_b = {1, 2}, pools_s2, 52.0
                nh = day_b * 24.0 + t * 0.5
                qid = q["qid"]
                chosen = eng.score_pool(pl[qid], cues_map[qid], qidx_map[qid], t, nh)[0]["id"]
                eng.on_recall_only(chosen, t, nh)
                tgt = q["target_drifted"] if (q["drift_wave"] in dr) else q["target_initial"]
                ok = chosen == tgt
                if u_s[t] < 0.20:
                    eng.apply_feedback(chosen, 2 if ok else -2, cues_map[qid], qidx_map[qid], t, nh, f"lh{seed}_{t}_u")
                elif u_s[t] < 0.70:
                    r = 1 if (ok != (v_s[t] < 0.15)) else -1
                    qwen_buf.append((chosen, r, cues_map[qid], qidx_map[qid], t, nh, f"lh{seed}_{t}_q"))
                if (t + 1) % QWEN_BATCH_INTERVAL == 0 and qwen_buf:
                    for item in qwen_buf:
                        eng.apply_feedback(*item)
                    qwen_buf.clear()
                if (t + 1) in checkpoints:
                    snap(t + 1)

            if seed == 1 and pol == "Hybrid_5D_RelGated":
                dsh_actions = list(eng.dsh_actions_log)
                dsh_actions.append({"op": "sweep", "day": 65.0})
                dsh_actions.append({"op": "snapshot", "tag": "post_600_turns_day65", "day": 65.0})
                dsh_out = call_ma_bridge(
                    {
                        "op": "dsh_simulate",
                        "events": [
                            {"id": r["id"], "text": r["text"], "day": r["day"]}
                            for r in corpus["rows_drifted_t2"]
                        ],
                        "actions": dsh_actions,
                    }
                )
                items_snap = dsh_out["snapshots"][0]["items"]
                stabs_confirmed = [v["stabilityHours"] for k, v in items_snap.items() if v["recallCount"] > 0]
                stabs_unconfirmed = [v["stabilityHours"] for k, v in items_snap.items() if v["recallCount"] == 0 and not k.endswith("_ack")]
                rets_confirmed = [v["retention"] for k, v in items_snap.items() if v["recallCount"] > 0]
                rets_unconfirmed = [v["retention"] for k, v in items_snap.items() if v["recallCount"] == 0 and not k.endswith("_ack")]
                dsh_verbatim_report = {
                    "dsh_ma_sha256": dsh_out["dsh_ma_sha256"],
                    "actions_replayed": len(eng.dsh_actions_log),
                    "confirmed_items_count": len(stabs_confirmed),
                    "confirmed_median_stability_h": round(float(np.median(stabs_confirmed)), 2) if stabs_confirmed else 0.0,
                    "unconfirmed_median_stability_h": round(float(np.median(stabs_unconfirmed)), 2) if stabs_unconfirmed else 0.0,
                    "confirmed_mean_retention_day65": round(float(np.mean(rets_confirmed)), 4) if rets_confirmed else 0.0,
                    "unconfirmed_mean_retention_day65": round(float(np.mean(rets_unconfirmed)), 4) if rets_unconfirmed else 0.0,
                    "archived_count_day65": sum(1 for v in items_snap.values() if v["archived"]),
                }

    exp_e_summary = {
        pol: {
            cp: {k: round(float(np.mean(v)), 4) for k, v in vals.items()}
            for cp, vals in cp_dict.items()
        }
        for pol, cp_dict in exp_e_curves.items()
    }

    wall_s = round(time.perf_counter() - t0, 2)
    summary_payload = {
        "stage": "R4",
        "corpus_meta": corpus["meta"],
        "invariants": invariants,
        "runtime_env": get_runtime_env(embedder.onnx_path),
        "timing": {
            "total_wall_seconds": wall_s,
            "bge_unique_texts_encoded": embedder.total_encoded,
            "bge_total_encode_ms": round(embedder.total_encode_ms, 2),
        },
        "config": {
            "feedback_scale": {"user_confirm": 2, "qwen_confirm": 1, "unknown": 0, "qwen_deny": -1, "user_correct": -2},
            "qwen_batch_interval_turns": QWEN_BATCH_INTERVAL,
            "short_half_life_hours": SHORT_HALF_LIFE_HOURS,
            "utility_decay_halflife_turns": UTILITY_DECAY_HALFLIFE_TURNS,
            "cred_decay_halflife_turns": CRED_DECAY_HALFLIFE_TURNS,
        },
        "exp_a_noise_sweep": exp_a,
        "exp_b_delay_sweep": exp_b_delay,
        "exp_c_duplicate_stress": exp_c_dup,
        "exp_d_wrong_reinforce_recovery": exp_d_recovery,
        "exp_e_long_horizon_600turns": exp_e_summary,
        "dsh_verbatim_lifecycle_day65": dsh_verbatim_report,
    }

    with (OUT_DIR / "r4_summary.json").open("w", encoding="utf-8") as f:
        json.dump(summary_payload, f, ensure_ascii=False, indent=2)
    with (OUT_DIR / "r4_results_raw.json").open("w", encoding="utf-8") as f:
        json.dump(
            {
                "stage": "R4",
                "seed1_noise015_per_query": exp_a_raw_seed1,
                "exp_d_recovery_curves": exp_d_recovery,
                "exp_e_long_horizon_curves": exp_e_summary,
            },
            f,
            ensure_ascii=False,
            indent=2,
        )

    print("=== R4-A: FEEDBACK NOISE SWEEP (15 seeds x 360 turns, Qwen 6-turn batch, post-drift) ===")
    for noise in ("0.0", "0.15", "0.35", "0.5"):
        print(f"\n-- Judge Noise = {noise} --")
        print(f"{'Policy':26s} | {'Repeat':6s} | {'Synon':6s} | {'Drift1':6s} | {'Unseen':6s} | {'NoAnsEx':7s}")
        for pol in policies:
            m = exp_a[noise][pol]
            print(f"{pol:26s} | {m['repeat_top1']:.4f} | {m['synonym_top1']:.4f} | {m['drift_wave1_top1']:.4f} | {m['unseen_top1']:.4f} | {m['no_answer_exp']:.4f}")

    print("\n=== R4-B: DELAYED QWEN BATCH SWEEP (noise=0.15) ===")
    for lag, m in exp_b_delay.items():
        print(f"  lag={lag:>2s} turns -> synonym={m['synonym_top1']:.4f}, drift_wave1={m['drift_wave1_top1']:.4f}, unseen={m['unseen_top1']:.4f}")

    print("\n=== R4-C: DUPLICATE FEEDBACK STRESS (noise=0.35) ===")
    for dup, d in exp_c_dup.items():
        print(f"  {dup}: Dedup(syn={d['Hybrid_5D_RelGated']['synonym_top1']:.4f}, dr1={d['Hybrid_5D_RelGated']['drift_wave1_top1']:.4f}, maxEv={d['Hybrid_5D_RelGated']['max_glob_evidence']:.1f}) vs NoDedup(syn={d['Hybrid_5D_NoDedup']['synonym_top1']:.4f}, dr1={d['Hybrid_5D_NoDedup']['drift_wave1_top1']:.4f}, maxEv={d['Hybrid_5D_NoDedup']['max_glob_evidence']:.1f})")

    print("\n=== R4-D: WRONG REINFORCEMENT LOCK-IN & USER CORRECTION (-2) RECOVERY ===")
    for pol, d in exp_d_recovery.items():
        print(f"  {pol:26s}: afterPoison={d['top1_after_wrong_reinforce']:.3f} -> c3={d['top1_after_3_correction_cycles']:.3f} -> c6={d['top1_after_6_correction_cycles']:.3f} -> c12={d['top1_after_12_correction_cycles']:.3f} | cycles_to_80%={d['cycles_to_reach_80pct']}")

    print("\n=== R4-E: 600-TURN LONG-HORIZON STABILITY (Drift @ t=200 & t=400) ===")
    for cp in ("0", "180", "240", "360", "420", "600"):
        row_s = []
        for pol in ("Base_MA_BGE", "Naive_AutoReinforce", "Hybrid_5D_Ungated", "Hybrid_5D_RelGated"):
            c = exp_e_summary[pol][cp]
            dr1 = c.get("drift_wave1", float("nan"))
            dr2 = c.get("drift_wave2", float("nan"))
            row_s.append(f"{pol[-8:]}:syn={c['synonym']:.3f}/un={c['unseen']:.2f}/d1={dr1:.2f}/d2={dr2:.2f}")
        print(f"  t={cp:>3s} | " + " | ".join(row_s))

    print("\nDSH Verbatim Lifecycle (Day 65):", json.dumps(dsh_verbatim_report, ensure_ascii=False))
    print("Invariants:", invariants)
    print(f"Wall time: {wall_s}s | Peak RSS MB: {round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)}")


if __name__ == "__main__":
    main()

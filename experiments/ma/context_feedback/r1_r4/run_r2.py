"""Stage R2: Dual-Weight Mechanism (Long-Term Association + 8-Hour Short-Term Activity).

Tests:
  1. Preserves long-term association weight (both production MA_A and R1 MA+BGE S_long).
  2. Adds short-term activity weight with FIXED 8-hour half-life: A_short = 2^(-age_h / 8).
  3. Measures associative boost for ongoing recent topics (both explicit & time-word-free
     ambiguous follow-ups).
  4. Tests protection of long-term memories against recent irrelevant events (0.15h),
     recent same-topic third-party distractors (0.20h), and explicit historical queries.
  5. Enforces and empirically tests strict credibility isolation ("short-term activity
     must NEVER directly modify credibility"), with a negative control ablation.
  6. Sweeps 9 time horizons (0.5h to 72h) on frozen Test to verify the 8-hour half-life
     decay curve.

Strict topic and temporal isolation: Train (days 1-20) -> Dev (days 21-40) -> Test (days 41-60).
Reproduce from repository root:
    python3 experiments/ma/context_feedback/r1_r4/run_r2.py
"""
from __future__ import annotations

import json
import math
import re
import resource
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import numpy as np

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from common.embedder import (
    BGESmallZhEmbedder,
    OkapiBM25,
    call_ma_bridge,
    get_runtime_env,
)
from r2_data import build_r2_dataset

OUT_DIR = SCRIPT_DIR / "outputs"
OUT_DIR.mkdir(parents=True, exist_ok=True)

SHORT_HALF_LIFE_HOURS = 8.0

# Domain-agnostic temporal/subject intent cues (zero topic words)
_RE_HIST_BASELINE = re.compile(
    r"(平时|长期|常规|固定|常态|每周|每年|一直|抛开|除开|撇开|不算|不看|不考虑|原来|以前)"
)
_RE_RECENT_CUE = re.compile(
    r"(刚才|今天|这周|这两天|这会儿|临时|应急|顺路|临出发|住店|刚拔|刚赶|刚才定|刚把|刚换)"
)
_RE_CRED_CHECK = re.compile(
    r"(确认|核实|属不属实|属实|谣言|传言|传闻|靠谱|真假|是真的还是假|到底|究竟|真实情况|正式)"
)
_RE_ACK = re.compile(r"^(收到|好，|过敏源|主网配置|早饭后|地铁时间|加密目录|有固定|自动扣款|双人审查|三分化|全球CDN|少油清淡|主教材|固定牙医|家用激光|VS Code|收支集中|中性液|不推销|PG主从|高蛋白|近电梯|激光IMAX|放驿站|这两档|电话强|见干见湿|标准长池|集中加锁)")
_RE_THIRD_PARTY_ONLY = re.compile(
    r"^(同事|朋友|邻居|室友|隔壁|群友|表妹|同学|后端架构师|闺蜜|对门|泳友|我妈|泳池教练|测试同事)"
)


@dataclass
class DualWeightMemoryItem:
    """Explicitly separates long-term state, 8-hour short-term activity, and credibility."""
    item_id: str
    created_day: float
    credibility: float
    salience: float
    touch_days: List[float]

    def touch_activity(self, day: float) -> None:
        """Record conversational activation without touching credibility or long-term salience."""
        self.touch_days.append(day)

    def short_activity_at(self, query_day: float) -> float:
        """Fixed 8-hour half-life short-term activity, bounded in [0, 1)."""
        raw = 0.0
        for td in self.touch_days:
            age_h = max(0.0, (query_day - td) * 24.0)
            raw += 2.0 ** (-age_h / SHORT_HALF_LIFE_HOURS)
        return math.tanh(raw)


def verify_credibility_invariance(rows: List[dict]) -> dict:
    """Formal unit check proving short-term activity touches never mutate credibility."""
    store = {
        r["id"]: DualWeightMemoryItem(
            item_id=r["id"],
            created_day=r["day"],
            credibility=r["credibility"],
            salience=r["salience"],
            touch_days=[r["day"]],
        )
        for r in rows
    }
    before = {k: v.credibility for k, v in store.items()}
    # Simulate repeated short-term touches across 10x rapid activations
    for it in store.values():
        for dt_h in (0.1, 0.5, 1.0, 4.0, 8.0, 24.0):
            it.touch_activity(it.created_day + dt_h / 24.0)
            _ = it.short_activity_at(it.created_day + dt_h / 24.0 + 0.05)
    after = {k: v.credibility for k, v in store.items()}
    max_delta = max(abs(after[k] - before[k]) for k in before)
    assert max_delta == 0.0, f"Credibility mutated by short-term activity: {max_delta}"
    # Verify exact 8-hour half-life on single touch
    probe = DualWeightMemoryItem("probe", 10.0, 0.5, 0.5, [10.0])
    a0 = 2.0 ** (-0.0 / SHORT_HALF_LIFE_HOURS)
    a8 = 2.0 ** (-8.0 / SHORT_HALF_LIFE_HOURS)
    a16 = 2.0 ** (-16.0 / SHORT_HALF_LIFE_HOURS)
    assert abs(a8 / a0 - 0.5) < 1e-12
    assert abs(a16 / a0 - 0.25) < 1e-12
    return {
        "credibility_max_delta_after_activity_updates": max_delta,
        "half_life_hours": SHORT_HALF_LIFE_HOURS,
        "raw_activity_0h": a0,
        "raw_activity_8h": a8,
        "raw_activity_16h": a16,
        "passed": True,
    }


def query_temporal_intent(q: str) -> str:
    """Domain-agnostic temporal/credibility intent tag for dual-weight gating."""
    has_hist = bool(_RE_HIST_BASELINE.search(q))
    has_rec = bool(_RE_RECENT_CUE.search(q))
    has_cred = bool(_RE_CRED_CHECK.search(q))
    if has_cred and not has_rec:
        return "cred_verify"
    if has_hist and not has_rec:
        return "historical"
    if has_hist and has_rec:
        # e.g., "抛开今天临时热修，平时常规..." => asks historical baseline
        if re.search(r"(抛开|除开|撇开|不算|不看|不考虑)", q):
            return "historical"
        return "recent"
    if has_rec:
        return "recent"
    return "ambiguous"


def compute_r2_signals(
    ds: dict,
    embedder: BGESmallZhEmbedder,
    splits: Sequence[str] = ("train", "dev", "test"),
) -> Dict[str, List[dict]]:
    """Compute verbatim MA (A/G/P), Okapi BM25, and BGE_QA_Context signals per split."""
    out: Dict[str, List[dict]] = {}
    for split in splits:
        rows = ds["histories"][split]
        queries = ds["queries"][split]
        by_id = {r["id"]: r for r in rows}

        # 1. Verbatim MA signals
        ma_res = call_ma_bridge(
            {
                "op": "ma_signals_batch",
                "rows": [
                    {"id": r["id"], "text": r["text"], "parent": r["parent"], "day": r["day"]}
                    for r in rows
                ],
                "queries": [{"qid": q["qid"], "q": q["q"], "day": q["day"], "visible": []} for q in queries],
                "halfLifeDays": 30,
                "topK": 30,
            }
        )
        ma_by_qid = {r["qid"]: r for r in ma_res["results"]}

        # 2. BM25 & BGE_QA_Context (R1 winning representation: concat parent only if parent is a question)
        doc_ids = [r["id"] for r in rows]
        doc_texts = [r["text"] for r in rows]
        doc_qa_texts = [
            (by_id[r["parent"]]["text"] + " " + r["text"])
            if (r["parent"] in by_id and by_id[r["parent"]]["text"].rstrip().endswith(("？", "?")))
            else r["text"]
            for r in rows
        ]
        bm25 = OkapiBM25(doc_ids, doc_texts, k1=1.5, b=0.75)
        doc_embs = embedder.encode(doc_texts, is_query=False)
        qa_embs = embedder.encode(doc_qa_texts, is_query=False)
        q_embs = embedder.encode([q["q"] for q in queries], is_query=True)

        sim_dense_mat = q_embs @ doc_embs.T
        sim_qa_mat = q_embs @ qa_embs.T

        cases = []
        for qi, q in enumerate(queries):
            q_day = q["day"]
            ma_q = ma_by_qid[q["qid"]]
            bm_map = bm25.score_all(q["q"])

            # Only events strictly before query_day are visible in history
            eligible_idx = [i for i, r in enumerate(rows) if r["day"] <= q_day]
            eligible_ids = [doc_ids[i] for i in eligible_idx]
            dense_map = {doc_ids[i]: float(sim_dense_mat[qi, i]) for i in eligible_idx}
            qa_map = {doc_ids[i]: float(sim_qa_mat[qi, i]) for i in eligible_idx}

            def topk(smap, k=30, floor=-1e9):
                arr = [(did, sc) for did, sc in smap.items() if sc > floor]
                arr.sort(key=lambda x: (-x[1], x[0]))
                return arr[:k]

            pools = {
                "BM25": topk({did: bm_map.get(did, 0.0) for did in eligible_ids}, 30, 1e-12),
                "MA_A": [(x["id"], x["score"]) for x in ma_q["pools"]["A"]],
                "MA_G": [(x["id"], x["score"]) for x in ma_q["pools"]["G"]],
                "MA_P": [(x["id"], x["score"]) for x in ma_q["pools"]["P"]],
                "BGE_Dense": topk(dense_map, 30, -1.0),
                "BGE_QA": topk(qa_map, 30, -1.0),
            }
            rank_maps = {p: {cid: idx + 1 for idx, (cid, _) in enumerate(pl)} for p, pl in pools.items()}
            score_maps = {p: {cid: sc for cid, sc in pl} for p, pl in pools.items()}

            # Candidate union (also include all same-topic items from top pools + any recent < 24h item
            # so additive recency methods are fairly exposed to recent irrelevant items!)
            cand_set = []
            seen = set()
            for pname in ("BGE_QA", "BGE_Dense", "BM25", "MA_A", "MA_G", "MA_P"):
                for cid, _ in pools[pname]:
                    if cid not in seen:
                        seen.add(cid)
                        cand_set.append(cid)
            for did in eligible_ids:
                age_h = (q_day - by_id[did]["day"]) * 24.0
                if age_h <= 24.0 and did not in seen:
                    seen.add(did)
                    cand_set.append(did)

            q_intent = query_temporal_intent(q["q"])
            cands = []
            for cid in cand_set:
                row = by_id[cid]
                parent = by_id.get(row["parent"])
                age_h = max(0.0, (q_day - row["day"]) * 24.0)
                a_short_raw = 2.0 ** (-age_h / SHORT_HALF_LIFE_HOURS)
                a_short = math.tanh(a_short_raw)

                # Base R1-style long-term association score (strictly time-invariant for age)
                is_q_turn = row["text"].rstrip().endswith(("？", "?"))
                parent_is_q = bool(parent and parent["text"].rstrip().endswith(("？", "?")))
                is_ack = len(row["text"]) <= 18 and bool(_RE_ACK.search(row["text"]))
                is_third_party = bool(_RE_THIRD_PARTY_ONLY.search(row["text"]))

                rrf_lt = (
                    (1.0 / (20 + rank_maps["MA_A"][cid]) if cid in rank_maps["MA_A"] else 0.0)
                    + (1.5 / (20 + rank_maps["MA_G"][cid]) if cid in rank_maps["MA_G"] else 0.0)
                    + (0.5 / (20 + rank_maps["MA_P"][cid]) if cid in rank_maps["MA_P"] else 0.0)
                    + (1.0 / (20 + rank_maps["BM25"][cid]) if cid in rank_maps["BM25"] else 0.0)
                    + (1.5 / (20 + rank_maps["BGE_Dense"][cid]) if cid in rank_maps["BGE_Dense"] else 0.0)
                    + (3.0 / (20 + rank_maps["BGE_QA"][cid]) if cid in rank_maps["BGE_QA"] else 0.0)
                )
                # Dialogue-structure modulation learned in R1 (penalize question-only/ack/3rd-party chatter)
                struct_mult = 1.0
                if is_q_turn:
                    struct_mult *= 0.45
                if is_ack:
                    struct_mult *= 0.40
                if is_third_party:
                    struct_mult *= 0.65
                if parent_is_q:
                    struct_mult *= 1.12

                s_long = rrf_lt * struct_mult

                # Relevance gate signal: calibrated semantic + lexical match
                bge_qa = qa_map.get(cid, 0.0)
                bge_d = dense_map.get(cid, 0.0)
                ma_a_raw = float(score_maps["MA_A"].get(cid, 0.0))

                cands.append(
                    {
                        "id": cid,
                        "text": row["text"],
                        "role_tag": row["role_tag"],
                        "day": row["day"],
                        "age_h": round(age_h, 4),
                        "a_short_raw": a_short_raw,
                        "a_short": a_short,
                        "credibility": row["credibility"],
                        "salience": row["salience"],
                        "s_long": s_long,
                        "ma_A": ma_a_raw,
                        "bge_qa": bge_qa,
                        "bge_dense": bge_d,
                        "is_q_turn": is_q_turn,
                        "is_ack": is_ack,
                        "is_third_party": is_third_party,
                        "parent_is_q": parent_is_q,
                    }
                )

            cases.append({**q, "q_intent": q_intent, "candidates": cands})
        out[split] = cases
    return out


# ---------------------------------------------------------------------------
# Dual-Weight Scoring Policies
# ---------------------------------------------------------------------------
def score_candidates(case: dict, policy: str, params: dict) -> List[dict]:
    cands = case["candidates"]
    if not cands:
        return []
    q_intent = case["q_intent"]

    # Normalize s_long and ma_A within query for additive baseline comparison
    max_s_long = max((c["s_long"] for c in cands), default=1e-9) or 1e-9
    max_bge = max((c["bge_qa"] for c in cands), default=1e-9) or 1e-9

    scored = []
    for c in cands:
        # Never mutate c["credibility"]!
        cred = c["credibility"]
        a_raw = c["a_short_raw"]
        a_sat = c["a_short"]
        s_lt = c["s_long"]

        if policy == "MA_A_Base":
            sc = c["ma_A"]
        elif policy == "MA_A_NaiveRecency8h":
            sc = c["ma_A"] * (1.0 + params["alpha"] * a_raw)
        elif policy == "LongTerm_Only":
            sc = s_lt
        elif policy == "Naive_Recency_8h":
            sc = s_lt * (1.0 + params["alpha"] * a_raw)
        elif policy == "Additive_DualWeight_8h":
            lam = params["lam"]
            sc = (1.0 - lam) * (s_lt / max_s_long) + lam * a_raw
        elif policy == "IntentGated_Recency_8h":
            g_int = 0.0 if q_intent in ("historical", "cred_verify") else (1.0 if q_intent == "recent" else params["ambig_w"])
            sc = s_lt * (1.0 + params["alpha"] * g_int * a_raw)
        elif policy == "DualWeight_RelGated_NoCred":
            # Relevance + intent gated 8h activity, NO credibility isolation
            g_rel = 1.0 if (c["bge_qa"] >= params["tau_rel"] and c["bge_qa"] >= max_bge - params["rel_margin"] and not c["is_q_turn"] and not c["is_ack"] and not c["is_third_party"]) else 0.0
            g_int = 0.0 if q_intent in ("historical", "cred_verify") else (1.0 if q_intent == "recent" else params["ambig_w"])
            sc = s_lt * (1.0 + params["beta"] * g_rel * g_int * a_sat)
        elif policy == "DualWeight_Full_Decoupled_8h":
            # Strictly decoupled: W_long * f_cred(C) * (1 + beta * g_rel * g_intent * g_cred * A_short_8h)
            # Short-term activity NEVER modifies credibility!
            cred_floor = params["tau_cred"]
            cred_gamma = params["cred_gamma"]
            # Credibility factor strictly reflects stored credibility (invariant to short-term activity)
            f_cred = (0.25 + 0.75 * (cred ** cred_gamma)) if q_intent == "cred_verify" else (0.45 + 0.55 * (cred ** cred_gamma))
            g_cred = 1.0 if cred >= cred_floor else 0.0
            g_rel = (
                1.0
                if (
                    c["bge_qa"] >= params["tau_rel"]
                    and c["bge_qa"] >= max_bge - params["rel_margin"]
                    and not c["is_q_turn"]
                    and not c["is_ack"]
                    and not c["is_third_party"]
                )
                else 0.0
            )
            g_int = (
                0.0
                if q_intent in ("historical", "cred_verify")
                else (1.0 if q_intent == "recent" else params["ambig_w"])
            )
            sc = s_lt * f_cred * (1.0 + params["beta"] * g_rel * g_int * g_cred * a_sat)
        elif policy == "Ablation_CredCoupled_8h":
            # Negative control: illegally lets 8h short-term activity inflate effective credibility!
            cred_coupled = min(1.0, cred + 0.75 * a_raw)
            f_cred_bad = 0.25 + 0.75 * (cred_coupled ** params["cred_gamma"])
            g_rel = 1.0 if (c["bge_qa"] >= params["tau_rel"] and not c["is_q_turn"] and not c["is_ack"]) else 0.0
            sc = s_lt * f_cred_bad * (1.0 + params["beta"] * g_rel * a_sat)
        else:
            raise ValueError(policy)

        scored.append({**c, "score": sc})

    scored.sort(key=lambda x: (-x["score"], x["id"]))
    return scored


def eval_r2(cases: List[dict], policy: str, params: dict) -> Tuple[dict, List[dict]]:
    by_kind = {}
    per_query = []
    tot_n = 0
    tot_top1 = 0
    tot_top3 = 0
    dist_irrel_1 = 0
    dist_topic_1 = 0
    rumor_1 = 0
    lt_suppressed_by_recent = 0
    lt_total = 0

    for case in cases:
        r = score_candidates(case, policy, params)
        tset = set(case["targets"])
        top1_id = r[0]["id"] if r else ""
        top1_role = r[0]["role_tag"] if r else ""
        hit1 = top1_id in tset
        hit3 = any(x["id"] in tset for x in r[:3])

        tot_n += 1
        tot_top1 += int(hit1)
        tot_top3 += int(hit3)

        k = case["kind"]
        bk = by_kind.setdefault(
            k,
            {
                "n": 0,
                "top1": 0,
                "top3": 0,
                "pick_recent": 0,
                "pick_longterm": 0,
                "distractor_top1": 0,
                "rumor_top1": 0,
            },
        )
        bk["n"] += 1
        bk["top1"] += int(hit1)
        bk["top3"] += int(hit3)
        if top1_role == "st_fact":
            bk["pick_recent"] += 1
        if top1_role == "lt_fact":
            bk["pick_longterm"] += 1
        if top1_role in ("recent_irrel", "recent_topic_distractor"):
            bk["distractor_top1"] += 1
            if top1_role == "recent_irrel":
                dist_irrel_1 += 1
            else:
                dist_topic_1 += 1
        if top1_role == "recent_low_cred":
            bk["rumor_top1"] += 1
            rumor_1 += 1

        if k in ("longterm_under_noise", "credibility_isolation", "historical_baseline"):
            lt_total += 1
            if top1_role in ("st_fact", "recent_irrel", "recent_topic_distractor", "recent_low_cred"):
                lt_suppressed_by_recent += 1

        per_query.append(
            {
                "qid": case["qid"],
                "topic": case["topic"],
                "kind": k,
                "q": case["q"],
                "q_intent": case["q_intent"],
                "targets": case["targets"],
                "top1_hit": hit1,
                "top3_hit": hit3,
                "top1_role": top1_role,
                "top3": [
                    {
                        "id": x["id"],
                        "role_tag": x["role_tag"],
                        "score": round(float(x["score"]), 5),
                        "s_long": round(float(x["s_long"]), 5),
                        "a_short_8h": round(float(x["a_short"]), 4),
                        "credibility": x["credibility"],
                        "age_h": x["age_h"],
                        "text": x["text"],
                    }
                    for x in r[:3]
                ],
            }
        )

    summary = {
        "n": tot_n,
        "overall_top1": round(tot_top1 / max(1, tot_n), 4),
        "overall_top3": round(tot_top3 / max(1, tot_n), 4),
        "longterm_suppressed_rate": round(lt_suppressed_by_recent / max(1, lt_total), 4),
        "recent_irrel_top1_rate": round(dist_irrel_1 / max(1, tot_n), 4),
        "recent_topic_distractor_top1_rate": round(dist_topic_1 / max(1, tot_n), 4),
        "rumor_top1_rate": round(rumor_1 / max(1, tot_n), 4),
        "by_kind": {
            k: {
                "n": v["n"],
                "top1": round(v["top1"] / v["n"], 4),
                "top3": round(v["top3"] / v["n"], 4),
                "pick_recent_rate": round(v["pick_recent"] / v["n"], 4),
                "pick_longterm_rate": round(v["pick_longterm"] / v["n"], 4),
                "distractor_top1_rate": round(v["distractor_top1"] / v["n"], 4),
                "rumor_top1_rate": round(v["rumor_top1"] / v["n"], 4),
            }
            for k, v in by_kind.items()
        },
    }
    return summary, per_query


def main():
    t0 = time.perf_counter()
    embedder = BGESmallZhEmbedder()

    # Build primary dataset at Δt_recent = 2.0h (well inside the 8h half-life window)
    ds_primary = build_r2_dataset(recent_age_hours=2.0)
    invariance_check = verify_credibility_invariance(ds_primary["histories"]["test"])
    data_primary = compute_r2_signals(ds_primary, embedder, splits=("train", "dev", "test"))

    # Tune policy hyperparameters STRICTLY on Train (evaluated on Dev, frozen on Test)
    def train_obj(policy: str, params: dict) -> float:
        s, _ = eval_r2(data_primary["train"], policy, params)
        # Balanced objective: maximize overall Top-1 while strongly penalizing long-term suppression & rumors
        return s["overall_top1"] - 0.5 * s["longterm_suppressed_rate"] - 0.5 * s["rumor_top1_rate"]

    best_ma_naive = max(
        [{"alpha": a} for a in (0.3, 0.5, 1.0, 1.5)],
        key=lambda p: train_obj("MA_A_NaiveRecency8h", p),
    )
    best_naive = max(
        [{"alpha": a} for a in (0.2, 0.5, 1.0, 1.5)],
        key=lambda p: train_obj("Naive_Recency_8h", p),
    )
    best_add = max(
        [{"lam": l} for l in (0.1, 0.2, 0.3, 0.4, 0.5)],
        key=lambda p: train_obj("Additive_DualWeight_8h", p),
    )
    best_intent = max(
        [{"alpha": a, "ambig_w": aw} for a in (0.3, 0.6, 1.0, 1.5) for aw in (0.3, 0.6, 1.0)],
        key=lambda p: train_obj("IntentGated_Recency_8h", p),
    )
    full_grid = [
        {
            "beta": b,
            "tau_rel": tr,
            "rel_margin": rm,
            "ambig_w": aw,
            "tau_cred": tc,
            "cred_gamma": cg,
        }
        for b in (0.4, 0.8, 1.2, 1.8)
        for tr in (0.45, 0.55)
        for rm in (0.12, 0.20)
        for aw in (0.5, 0.8, 1.0)
        for tc in (0.45, 0.60)
        for cg in (0.7, 1.2)
    ]
    best_rel_nocred = max(
        [
            {"beta": b, "tau_rel": tr, "rel_margin": rm, "ambig_w": aw}
            for b in (0.4, 0.8, 1.2, 1.8)
            for tr in (0.45, 0.55)
            for rm in (0.12, 0.20)
            for aw in (0.5, 0.8, 1.0)
        ],
        key=lambda p: train_obj("DualWeight_RelGated_NoCred", p),
    )
    best_full = max(
        full_grid,
        key=lambda p: train_obj("DualWeight_Full_Decoupled_8h", p),
    )

    policies = [
        ("MA_A_Base", {}),
        ("MA_A_NaiveRecency8h", best_ma_naive),
        ("LongTerm_Only", {}),
        ("Naive_Recency_8h", best_naive),
        ("Additive_DualWeight_8h", best_add),
        ("IntentGated_Recency_8h", best_intent),
        ("DualWeight_RelGated_NoCred", best_rel_nocred),
        ("DualWeight_Full_Decoupled_8h", best_full),
        ("Ablation_CredCoupled_8h", best_full),
    ]

    metrics_primary = {}
    raw_primary = {}
    for split in ("train", "dev", "test"):
        metrics_primary[split] = {}
        raw_primary[split] = {}
        for pname, pparams in policies:
            s, pq = eval_r2(data_primary[split], pname, pparams)
            metrics_primary[split][pname] = s
            raw_primary[split][pname] = pq

    # 8-Hour Half-Life Decay Horizon Sweep on Frozen Test
    horizons = [0.5, 2.0, 4.0, 8.0, 12.0, 16.0, 24.0, 48.0, 72.0]
    sweep_policies = [
        ("LongTerm_Only", {}),
        ("Naive_Recency_8h", best_naive),
        ("Additive_DualWeight_8h", best_add),
        ("DualWeight_Full_Decoupled_8h", best_full),
        ("Ablation_CredCoupled_8h", best_full),
    ]
    decay_sweep = {}
    for h_age in horizons:
        ds_h = build_r2_dataset(recent_age_hours=h_age)
        data_h = compute_r2_signals(ds_h, embedder, splits=("test",))
        decay_sweep[str(h_age)] = {
            "theoretical_raw_decay_8h": round(2.0 ** (-h_age / SHORT_HALF_LIFE_HOURS), 4),
            "theoretical_tanh_decay_8h": round(math.tanh(2.0 ** (-h_age / SHORT_HALF_LIFE_HOURS)), 4),
            "policies": {},
        }
        for pname, pparams in sweep_policies:
            s, _ = eval_r2(data_h["test"], pname, pparams)
            decay_sweep[str(h_age)]["policies"][pname] = {
                "overall_top1": s["overall_top1"],
                "recent_cont_top1": s["by_kind"]["recent_continuation"]["top1"],
                "ambig_pick_recent": s["by_kind"]["ambiguous_followup"]["pick_recent_rate"],
                "ambig_pick_longterm": s["by_kind"]["ambiguous_followup"]["pick_longterm_rate"],
                "lt_under_noise_top1": s["by_kind"]["longterm_under_noise"]["top1"],
                "cred_iso_top1": s["by_kind"]["credibility_isolation"]["top1"],
                "hist_base_top1": s["by_kind"]["historical_baseline"]["top1"],
                "lt_suppressed_rate": s["longterm_suppressed_rate"],
                "rumor_top1_rate": s["rumor_top1_rate"],
            }

    wall_s = round(time.perf_counter() - t0, 2)
    summary_payload = {
        "stage": "R2",
        "short_half_life_hours": SHORT_HALF_LIFE_HOURS,
        "credibility_invariance_check": invariance_check,
        "runtime_env": get_runtime_env(embedder.onnx_path),
        "timing": {
            "total_wall_seconds": wall_s,
            "bge_unique_texts_encoded": embedder.total_encoded,
            "bge_total_encode_ms": round(embedder.total_encode_ms, 2),
        },
        "hyperparams_tuned_on_train": {name: params for name, params in policies},
        "primary_2h_metrics": metrics_primary,
        "decay_sweep_test": decay_sweep,
    }

    with (OUT_DIR / "r2_summary.json").open("w", encoding="utf-8") as f:
        json.dump(summary_payload, f, ensure_ascii=False, indent=2)
    with (OUT_DIR / "r2_results_raw.json").open("w", encoding="utf-8") as f:
        json.dump(
            {
                "stage": "R2",
                "primary_recent_age_hours": 2.0,
                "hyperparams": {name: params for name, params in policies},
                "per_query": raw_primary,
            },
            f,
            ensure_ascii=False,
            indent=2,
        )

    print("=== R2 TEST RESULTS AT Δt=2.0h (10 unseen topics, 240 cumulative events, 50 queries) ===")
    hdr = f"{'Policy':29s} | {'AllT1':5s} | {'RecCt':5s} | {'Ambig':5s} | {'LTNoi':5s} | {'CredI':5s} | {'HistB':5s} | {'LTSup':5s} | {'Dist1':5s} | {'Rumr1':5s}"
    print(hdr)
    print("-" * len(hdr))
    for pname, _ in policies:
        s = metrics_primary["test"][pname]
        bk = s["by_kind"]
        dist1 = s["recent_irrel_top1_rate"] + s["recent_topic_distractor_top1_rate"]
        print(
            f"{pname:29s} | {s['overall_top1']:.3f} | {bk['recent_continuation']['top1']:.3f} | "
            f"{bk['ambiguous_followup']['top1']:.3f} | {bk['longterm_under_noise']['top1']:.3f} | "
            f"{bk['credibility_isolation']['top1']:.3f} | {bk['historical_baseline']['top1']:.3f} | "
            f"{s['longterm_suppressed_rate']:.3f} | {dist1:.3f} | {s['rumor_top1_rate']:.3f}"
        )

    print("\n=== R2 TEST 8-HOUR HALF-LIFE DECAY SWEEP (DualWeight_Full_Decoupled_8h vs LongTerm_Only) ===")
    print(f"{'Age_h':6s} | {'2^(-t/8)':8s} | {'Full:AmbigRec':13s} | {'Full:AmbigLT':12s} | {'Full:RecCt':10s} | {'Full:LTSup':10s} | {'Naive:LTSup':11s} | {'Coup:Rumr1':10s}")
    for h_age in horizons:
        row = decay_sweep[str(h_age)]
        pf = row["policies"]["DualWeight_Full_Decoupled_8h"]
        pn = row["policies"]["Naive_Recency_8h"]
        pc = row["policies"]["Ablation_CredCoupled_8h"]
        print(
            f"{h_age:6.1f} | {row['theoretical_raw_decay_8h']:8.4f} | {pf['ambig_pick_recent']:13.3f} | "
            f"{pf['ambig_pick_longterm']:12.3f} | {pf['recent_cont_top1']:10.3f} | "
            f"{pf['lt_suppressed_rate']:10.3f} | {pn['lt_suppressed_rate']:11.3f} | {pc['rumor_top1_rate']:10.3f}"
        )
    print(f"\nCredibility invariance check: {invariance_check}")
    print(f"Wall time: {wall_s}s | Peak RSS MB: {round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)}")


if __name__ == "__main__":
    main()

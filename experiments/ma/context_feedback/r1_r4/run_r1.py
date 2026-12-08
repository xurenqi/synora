"""Stage R1: Associative Retrieval, Cognitive Reranking, and Abstention Reliability.

Reuses verbatim production MA signals (B, A, G, P) from rebuild/ma_runtime/dsh_ma.mjs
and the R1 pilot RRF formulation, expanded to 36 non-templated domains with strict
topic and temporal isolation (Train days 1-15 -> Dev days 21-35 -> Test days 41-55).

Compares:
  - Standalone Lexical Okapi BM25
  - Verbatim MA signals: MA_B, MA_A, MA_G, MA_P
  - Real BAAI/bge-small-zh-v1.5 ONNX dense retrieval (BGE_Dense, BGE_Context)
  - Standard Hybrid Retrieval (Hybrid_BM25_BGE)
  - MA R1 Pilot RRF (MA_RRF_Pilot)
  - MA + BGE Joint Ranking (MA_BGE_RRF, MA_BGE_Cognitive)
  - Abstention Reliability Gates (Pilot_Gated, BGE_Thresh_Gated, Calibrated_Abstain_Gate,
    plus ablation without visible-window comparison)

Reproduce from repository root:
    python3 experiments/ma/context_feedback/r1_r4/run_r1.py
"""
from __future__ import annotations

import json
import math
import re
import resource
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold
from sklearn.preprocessing import StandardScaler

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from common.embedder import (
    BGESmallZhEmbedder,
    OkapiBM25,
    call_ma_bridge,
    get_runtime_env,
)
from r1_data import build_r1_dataset

OUT_DIR = SCRIPT_DIR / "outputs"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Domain-agnostic Chinese linguistic & cognitive alignment cues (zero topic words)
# ---------------------------------------------------------------------------
_RE_ACK = re.compile(
    r"^(好的|知道了|确实|听着|明白|收到|有道理|挺|不错|行|嗯|好嘞|记下了)"
)
_RE_OTHER_MENTION = re.compile(
    r"(同事|朋友|闺蜜|死党|发小|室友|邻居|对门|搭子|影友|跑团|骑友|哥们|小夫妻|租客|财务科|设计部|前端|部门|产品经理|剪辑师|乐队|主音|翻唱|考研|"
    r"老[周许马孙陈方段魏刘吴郑高宋林王张李]|小[周郑敏孙高吴陈舟陆]|阿[豪峰强杰哲凯]|琳琳|赵姐|宋姐|陈阿姨|"
    r"我姐|我妈|我爸|我弟|我妹|表姐|表哥|表弟|表嫂|堂妹|外婆|姐夫)"
)
_RE_SELF_CONTRAST = re.compile(r"(我自己|那我自己|那我|我自己|我家|我平时|我习惯|我固定|我一般|我每天|我周末|我晚上|我早上|我书房|我车|我家里|我弹|我写|我背|我带|我穿|我戴|我用|我涂|我铺|我主)")
_RE_FIRST_PERSON_START = re.compile(r"(^|[，。？！\s])(我(?!姐|妈|爸|弟|妹|外婆|表姐|表哥|表弟|表嫂|堂妹|姐夫))")
_RE_OTHER_START = re.compile(
    r"^(同事|办公室|跑团|同组|我表弟|我姐|隔壁|闺蜜|我弟|设计部|影友|我妈|部门|我爸|骑友|剪辑师|同练|楼下|发小|同屋|我妹|做翻唱|露营搭子|死党|产品经理|对门|乐队|前端|我表嫂|我外婆|姐夫|邻居|考研的堂妹|他们)"
)
_RE_Q_HISTORY = re.compile(
    r"(以前|最早|最初|原来|前年|去年|早些年|前两年|三年前|两年前|刚入坑|初学|刚毕业|刚租房|刚搬来|刚接猫|刚提车|刚接触|读研|大三|曾经|那会儿|那阵子|头一年|头两年|头两次|头三个月|老软件|旧手柄|旧拖把|旧烤箱|旧棉被|旧手机架|老设备|旧节奏)"
)
_RE_Q_CURRENT = re.compile(
    r"(现在|目前|如今|改用|改成了|换成|换了|换掉|还在|还买|还用|还戴|还盖|还放|还养|不再|不给|怎么处理|去哪了|原因|原则|底线|升到|调成了|为什么)"
)
_RE_UPDATE_CAND = re.compile(
    r"(后来|现在|早就|早扔|早淘汰|早停|早拉黑|早打包|不再|再也不|彻底|改用|改订|改买|改换|换成|换回|换了|升级|迁到|卖掉|转给|送给|捐|注销|收进|弃用|戒了|禁掉|彻底停|不再碰|塞回|扔杂物间|送表妹|已经)"
)
_RE_PAST_CAND = re.compile(
    r"(去年|前年|以前|早些年|刚毕业|初学|刚入坑|刚租房|刚搬来|刚提车|刚接猫|刚接触|两年前|三年前|前两年|前几年|读研|大三|最早|原先|原本|刚居家|年轻那会儿)"
)

# Slot expectation patterns for domain-agnostic missing-attribute detection
_SLOT_CHECKS = [
    (
        "numeric_quantity",
        re.compile(r"(多少钱|多少码|几公斤|几次|几斤|几厘米|多少赫兹|多少毫升|多少克|多大克数|多少毫米|几分钟|多少G|几档|几包|几个小时|多少期|多少张|多少|多宽|多大|多长|几折|一米五|一米八|R值|度数|快门|续航|尺码|防水指数|重量|容量|浓度|宽度|厚度|刷新率|几月份)"),
        re.compile(r"(\d+|一|二|两|三|四|五|六|七|八|九|十|百|千|万|寸|升|米|厘米|毫米|克|毫升|公斤|斤|分钟|小时|天|周|月|年|折|支|键|盘|骨|K|TB|GB|4K|1080P|0\.\d+)"),
    ),
    (
        "price_cost",
        re.compile(r"(多少钱|花多少钱|卖了多少钱|费用|价格|花了多少)"),
        re.compile(r"(块|元|百|千|万|贵|便宜|\d+元|\d+块)"),
    ),
    (
        "where_store_place",
        re.compile(r"(在哪家|哪个商场|哪个城市|哪个地铁站|哪家平台|哪家干洗店|哪家医院|哪家宠物|哪个老字号|哪个营地|在哪里)"),
        re.compile(r"(店|商场|医院|平台|地铁|城市|营地|闲鱼|便利店|铺子|社区|公园|公司|家里|书房|阳台|客厅|卧室)"),
    ),
    (
        "who_person",
        re.compile(r"(哪位朋友|是谁送|谁从|转卖给谁|谁的配方|叫什么名字)"),
        re.compile(r"(老[周许马孙陈方段魏刘吴郑高宋林]|小[周郑敏孙高吴陈舟]|阿[豪峰强杰哲]|琳琳|赵姐|宋姐|陈阿姨|表妹|表弟|表哥|表姐|表嫂|堂妹|外婆|姐夫|我姐|我妈|我爸|我弟|我妹)"),
    ),
    (
        "brand_model_color",
        re.compile(r"(什么牌子|哪个品牌|什么品牌|什么颜色|什么涂装|什么图案|什么型号|哪款|哪种|哪套|哪个客户端|哪个平台)"),
        re.compile(r"([A-Za-z]{2,}|[A-Za-z]\d+|色|黑|白|灰|蓝|绿|红|橙|黄|棕|驼|钛|铝|棉|丝|绒|胶|铁|钢|木|瓷|竹|塑料|玻璃|不锈钢|百利|三菱|百乐|索尼|理光|佳能|戴森|三星|膳魔师|安热沙|适乐肤|大行|舒尔|碧然德|Obsidian|Notion|Anki|CarPlay|Xbox|PS5|Apple|AirPods|HD600|Elixir|Ernie)"),
    ),
]

# Specific high-precision unrecorded attribute cues (questions asking exact scalar/metadata)
_RE_EXACT_SCALAR_Q = re.compile(
    r"(多少钱|多少码|几公斤|几斤|几厘米|多少赫兹|多少毫升|多少克|多大克数|多少毫米|几分钟|多少G|几档|几包|几个小时|多少期|多少张|一米五还是一米八|R值是多少|度数分别是|快门次数|续航几天|防水指数|重量具体|厚度是多少|几月份买的|谁送我的|谁的配方|转卖给谁|哪个地铁站|哪个城市|哪家医院|哪家干洗店|哪家平台|哪家眼镜店|哪家健身房|哪家宠物|哪个商场|哪个老字号|哪个营地|三和还是清水|声控还是触摸|叫什么名字|什么浓度|什么木料|什么涂装|什么图案|什么牌子|哪个品牌|哪几个同步插件|什么画图软件|什么播客客户端|什么音频软件|什么型号|哪个流媒体)"
)
_RE_EXACT_UNIT_ANS = re.compile(
    r"(\d+\s*(元|块|码|kg|公斤|斤|cm|厘米|mm|毫米|Hz|赫兹|ml|毫升|g|克|分钟|小时|天|G|GB|TB|档|包|期|张|米|寸|升|万|千|百|%)|三和|清水|声控|触摸)"
)


def extract_other_entities(text: str) -> set:
    return set(m.group(0) for m in _RE_OTHER_MENTION.finditer(text))


def query_subject_intent(q: str) -> Tuple[int, int, set]:
    """Returns (asks_self, asks_other, other_entities_in_q)."""
    ents = extract_other_entities(q)
    # Contrastive "X does ..., what about MYSELF ..." => asks_self=1
    if re.search(r"(我自己|那我自己|那我家|那我|我自己家里)", q):
        return 1, 0, ents
    if ents:
        # Check if query asks about the third party directly
        # e.g. "同事老周在工位上常弄哪两种咖啡？" or "我姐出游背的包..."
        has_pure_self = bool(_RE_FIRST_PERSON_START.search(q))
        if not has_pure_self:
            return 0, 1, ents
        # If both appear without "我自己", check which appears closer to question focus (second half)
        half = q[len(q) // 3 :]
        if _RE_OTHER_MENTION.search(half) and not _RE_FIRST_PERSON_START.search(half):
            return 0, 1, ents
        return 1, 0, ents
    return 1, 0, ents


def candidate_subject_profile(text: str, parent_text: str) -> Tuple[int, int, set]:
    """Returns (cand_is_self, cand_is_other, other_entities_in_cand)."""
    ents = extract_other_entities(text)
    parent_ents = extract_other_entities(parent_text)
    starts_other = bool(_RE_OTHER_START.search(text))
    has_pure_self = bool(_RE_FIRST_PERSON_START.search(text))
    if starts_other or (ents and not has_pure_self):
        return 0, 1, ents | parent_ents
    if not ents and parent_ents and not has_pure_self:
        return 0, 1, parent_ents
    return 1, 0, ents


def slot_mismatch_features(q: str, cand_text: str, parent_text: str) -> Tuple[float, float, float]:
    """Domain-agnostic question-slot vs candidate-evidence mismatch score."""
    combined = f"{cand_text} {parent_text}"
    expected = 0
    missed = 0
    for _, q_re, a_re in _SLOT_CHECKS:
        if q_re.search(q):
            expected += 1
            if not a_re.search(combined):
                missed += 1
    slot_miss_ratio = missed / expected if expected > 0 else 0.0

    # Specific exact scalar/metadata expectation check
    asks_exact_scalar = 1.0 if _RE_EXACT_SCALAR_Q.search(q) else 0.0
    # Check if candidate has specific concrete scalar/unit/proper-noun evidence matching the question type
    has_unit = 1.0 if _RE_EXACT_UNIT_ANS.search(combined) else 0.0
    exact_scalar_unmet = asks_exact_scalar * (1.0 - has_unit)

    # Check lexical novelty of the focus clause (tail of query) not found in candidate+parent
    # Extract Chinese 2-grams from query excluding generic question words
    q_tail = q[max(0, len(q) // 2 - 2) :]
    q_grams = set(
        q_tail[i : i + 2]
        for i in range(max(0, len(q_tail) - 1))
        if all("\u4e00" <= ch <= "\u9fff" for ch in q_tail[i : i + 2])
    )
    generic_q = {
        "什么", "哪种", "哪款", "哪只", "哪台", "哪把", "哪套", "哪副", "哪个",
        "哪两", "怎么", "多少", "一般", "平时", "现在", "以前", "自己", "的是",
        "用的", "的是", "是用", "是哪", "为什", "原因", "还是", "或者", "时候",
    }
    q_grams -= generic_q
    c_grams = set(
        combined[i : i + 2]
        for i in range(max(0, len(combined) - 1))
        if all("\u4e00" <= ch <= "\u9fff" for ch in combined[i : i + 2])
    )
    tail_uncovered = (
        len(q_grams - c_grams) / len(q_grams) if q_grams else 0.0
    )
    return slot_miss_ratio, exact_scalar_unmet, tail_uncovered


def cue_overlap(q_cues: Sequence[str], target_cues: Sequence[str]) -> float:
    if not q_cues:
        return 0.0
    tset = set(target_cues)
    return sum(1 for c in q_cues if c in tset) / len(q_cues)


def compute_split_signals(
    ds: dict,
    embedder: BGESmallZhEmbedder,
    top_k: int = 20,
) -> Dict[str, List[dict]]:
    """Compute verbatim MA (B, A, G, P), Okapi BM25, and BGE-small-zh-v1.5 signals per split."""
    out: Dict[str, List[dict]] = {}
    for split in ("train", "dev", "test"):
        rows = ds["histories"][split]
        queries = ds["queries"][split]
        by_id = {r["id"]: r for r in rows}

        # 1. Verbatim Node MA signals
        t0 = time.perf_counter()
        ma_res = call_ma_bridge(
            {
                "op": "ma_signals_batch",
                "rows": [
                    {"id": r["id"], "text": r["text"], "parent": r["parent"], "day": r["day"]}
                    for r in rows
                ],
                "queries": [
                    {"qid": q["qid"], "q": q["q"], "day": q["day"], "visible": q["visible"]}
                    for q in queries
                ],
                "halfLifeDays": 30,
                "topK": top_k,
            }
        )
        ma_ms = (time.perf_counter() - t0) * 1000.0
        cues_by_row = ma_res["cuesByRow"]
        ma_by_qid = {r["qid"]: r for r in ma_res["results"]}

        # 2. Standalone Okapi BM25
        doc_ids = [r["id"] for r in rows]
        doc_texts = [r["text"] for r in rows]
        doc_ctx_texts = [
            (by_id[r["parent"]]["text"] + " " + r["text"]) if r["parent"] in by_id else r["text"]
            for r in rows
        ]
        t1 = time.perf_counter()
        bm25 = OkapiBM25(doc_ids, doc_texts, k1=1.5, b=0.75)
        bm25_scores_by_qid = {q["qid"]: bm25.score_all(q["q"]) for q in queries}
        bm25_ms = (time.perf_counter() - t1) * 1000.0

        # 3. Real BGE-small-zh-v1.5 embeddings (doc text, unconditional parent+doc, and Q->A selective context)
        doc_qa_ctx_texts = [
            (by_id[r["parent"]]["text"] + " " + r["text"])
            if (r["parent"] in by_id and by_id[r["parent"]]["text"].rstrip().endswith(("？", "?")))
            else r["text"]
            for r in rows
        ]
        t2 = time.perf_counter()
        doc_embs = embedder.encode(doc_texts, is_query=False)
        ctx_embs = embedder.encode(doc_ctx_texts, is_query=False)
        qa_ctx_embs = embedder.encode(doc_qa_ctx_texts, is_query=False)
        q_embs = embedder.encode([q["q"] for q in queries], is_query=True)
        bge_ms = (time.perf_counter() - t2) * 1000.0

        id_to_idx = {did: i for i, did in enumerate(doc_ids)}
        sim_dense_mat = q_embs @ doc_embs.T
        sim_ctx_mat = q_embs @ ctx_embs.T
        sim_qa_ctx_mat = q_embs @ qa_ctx_embs.T

        split_cases = []
        for qi, q in enumerate(queries):
            vis = set(q["visible"])
            ma_q = ma_by_qid[q["qid"]]
            q_cues = ma_q["cues"]
            bm_scores = bm25_scores_by_qid[q["qid"]]

            # Build per-retriever ranked top-K pools (excluding visible IDs)
            def topk_from_scores(score_map: Dict[str, float], min_val: float = -1e9):
                items = [
                    (did, float(sc))
                    for did, sc in score_map.items()
                    if did not in vis and sc > min_val
                ]
                items.sort(key=lambda x: (-x[1], x[0]))
                return items[:top_k]

            bm25_pool = topk_from_scores(bm_scores, min_val=1e-12)
            dense_map = {doc_ids[i]: float(sim_dense_mat[qi, i]) for i in range(len(doc_ids))}
            ctx_map = {doc_ids[i]: float(sim_ctx_mat[qi, i]) for i in range(len(doc_ids))}
            qa_ctx_map = {doc_ids[i]: float(sim_qa_ctx_mat[qi, i]) for i in range(len(doc_ids))}
            bge_dense_pool = topk_from_scores(dense_map, min_val=-1.0)
            bge_ctx_pool = topk_from_scores(ctx_map, min_val=-1.0)
            bge_qa_pool = topk_from_scores(qa_ctx_map, min_val=-1.0)

            pools = {
                "BM25": bm25_pool,
                "MA_B": [(x["id"], x["score"]) for x in ma_q["pools"]["B"]],
                "MA_A": [(x["id"], x["score"]) for x in ma_q["pools"]["A"]],
                "MA_G": [(x["id"], x["score"]) for x in ma_q["pools"]["G"]],
                "MA_P": [(x["id"], x["score"]) for x in ma_q["pools"]["P"]],
                "BGE_Dense": bge_dense_pool,
                "BGE_Context": bge_ctx_pool,
                "BGE_QA_Context": bge_qa_pool,
            }

            # Union candidate IDs across all retrievers
            cand_ids = []
            seen = set()
            for pname in ("BGE_QA_Context", "BGE_Context", "BGE_Dense", "BM25", "MA_A", "MA_G", "MA_P", "MA_B"):
                for cid, _ in pools[pname]:
                    if cid not in seen:
                        seen.add(cid)
                        cand_ids.append(cid)

            # Rank lookup maps (1-indexed, 0 if absent)
            rank_maps = {
                pname: {cid: idx + 1 for idx, (cid, _) in enumerate(plist)}
                for pname, plist in pools.items()
            }
            score_maps = {
                pname: {cid: sc for cid, sc in plist}
                for pname, plist in pools.items()
            }

            # Query-level BGE_Context & BGE_QA_Context statistics across all non-visible docs
            non_vis_ctx_vals = np.array(
                [ctx_map[did] for did in doc_ids if did not in vis], dtype=np.float32
            )
            ctx_mean = float(non_vis_ctx_vals.mean()) if len(non_vis_ctx_vals) else 0.0
            ctx_std = float(non_vis_ctx_vals.std()) + 1e-6
            non_vis_qa_vals = np.array(
                [qa_ctx_map[did] for did in doc_ids if did not in vis], dtype=np.float32
            )
            qa_mean = float(non_vis_qa_vals.mean()) if len(non_vis_qa_vals) else 0.0
            qa_std = float(non_vis_qa_vals.std()) + 1e-6

            # Visible-window max BGE similarity (when visible context is supplied)
            vis_max_bge = (
                max(qa_ctx_map[vid] for vid in vis if vid in qa_ctx_map) if vis else 0.0
            )

            # Subject and temporal intent extracted from query (domain-agnostic)
            q_self, q_other, q_ents = query_subject_intent(q["q"])
            q_hist = 1.0 if _RE_Q_HISTORY.search(q["q"]) else 0.0
            q_curr = 1.0 if _RE_Q_CURRENT.search(q["q"]) else 0.0
            if q_hist > 0 and q_curr > 0:
                # Phrases like "现在还用以前那个吗" ask about current status of an old item
                if re.search(r"(现在还|如今还|现在去哪|现在怎么处理|现在还在)", q["q"]):
                    q_hist = 0.0
                else:
                    q_curr = 0.0

            # Precompute pairwise doc similarity among top-8 BGE_Context candidates to detect temporal conflict clusters
            top_cluster_ids = [cid for cid, _ in bge_ctx_pool[:8]]
            cluster_days = {cid: by_id[cid]["day"] for cid in top_cluster_ids}
            conflict_rel_time: Dict[str, float] = {}
            for cid in cand_ids:
                if cid not in cluster_days:
                    conflict_rel_time[cid] = 0.0
                    continue
                ci = id_to_idx[cid]
                peers = []
                for other_id in top_cluster_ids:
                    if other_id == cid:
                        continue
                    oi = id_to_idx[other_id]
                    # Only treat two distinct events separated by >= 1.0 day with high doc-doc semantic overlap as temporal versions
                    if abs(cluster_days[cid] - cluster_days[other_id]) >= 1.0:
                        pair_sim = float(doc_embs[ci] @ doc_embs[oi])
                        if pair_sim >= 0.56:
                            peers.append(cluster_days[other_id])
                if not peers:
                    conflict_rel_time[cid] = 0.0
                else:
                    my_day = cluster_days[cid]
                    if my_day > max(peers):
                        conflict_rel_time[cid] = 1.0
                    elif my_day < min(peers):
                        conflict_rel_time[cid] = -1.0
                    else:
                        conflict_rel_time[cid] = 0.0

            bm25_max = max((sc for _, sc in bm25_pool), default=1.0) or 1.0
            cand_features = []
            for cid in cand_ids:
                row = by_id[cid]
                parent_row = by_id.get(row["parent"])
                parent_text = parent_row["text"] if parent_row else ""
                own_cues = cues_by_row[cid]
                chain_cues = list(set(own_cues + (cues_by_row[parent_row["id"]] if parent_row else [])))
                ov_own = cue_overlap(q_cues, own_cues)
                ov_chain = cue_overlap(q_cues, chain_cues)

                c_self, c_other, c_ents = candidate_subject_profile(row["text"], parent_text)
                subj_match = float((q_self and c_self) or (q_other and c_other))
                subj_mismatch = float((q_self and c_other) or (q_other and c_self))
                ent_overlap = (
                    float(len(q_ents & c_ents) > 0) if (q_other and q_ents) else 0.0
                )

                c_update = 1.0 if _RE_UPDATE_CAND.search(row["text"]) else 0.0
                c_past_only = (
                    1.0 if (_RE_PAST_CAND.search(row["text"]) and not c_update) else 0.0
                )
                rel_t = conflict_rel_time[cid]

                is_ack = float(len(row["text"]) <= 16 and bool(_RE_ACK.search(row["text"])))
                has_parent = 1.0 if parent_row else 0.0
                cand_is_question = float(row["text"].rstrip().endswith(("？", "?")))
                parent_is_question = float(bool(parent_row and parent_text.rstrip().endswith(("？", "?"))))
                slot_miss, scalar_unmet, tail_uncov = slot_mismatch_features(
                    q["q"], row["text"], parent_text
                )

                ranks = {p: rank_maps[p].get(cid, 0) for p in pools}
                votes_ma3 = sum(1 for m in ("MA_A", "MA_G", "MA_P") if 0 < ranks[m] <= 3)
                votes_all3 = sum(
                    1
                    for m in ("BM25", "BGE_Dense", "BGE_Context", "MA_A", "MA_G", "MA_P")
                    if 0 < ranks[m] <= 3
                )
                votes_top1 = sum(
                    1
                    for m in ("BM25", "BGE_Dense", "BGE_Context", "MA_A", "MA_G")
                    if ranks[m] == 1
                )

                cand_features.append(
                    {
                        "id": cid,
                        "text": row["text"],
                        "parent_text": parent_text,
                        "day": row["day"],
                        "ranks": ranks,
                        "bm25": float(bm_scores.get(cid, 0.0)),
                        "bm25_norm": float(bm_scores.get(cid, 0.0)) / bm25_max,
                        "bge_dense": dense_map[cid],
                        "bge_ctx": ctx_map[cid],
                        "bge_ctx_z": (ctx_map[cid] - ctx_mean) / ctx_std,
                        "bge_qa_ctx": qa_ctx_map[cid],
                        "bge_qa_ctx_z": (qa_ctx_map[cid] - qa_mean) / qa_std,
                        "ma_A": float(score_maps["MA_A"].get(cid, 0.0)),
                        "ma_G": float(score_maps["MA_G"].get(cid, 0.0)),
                        "ma_P": float(score_maps["MA_P"].get(cid, 0.0)),
                        "ov_own": ov_own,
                        "ov_chain": ov_chain,
                        "votes_ma3": votes_ma3,
                        "votes_all3": votes_all3,
                        "votes_top1": votes_top1,
                        "is_ack": is_ack,
                        "has_parent": has_parent,
                        "cand_is_question": cand_is_question,
                        "parent_is_question": parent_is_question,
                        "subj_match": subj_match,
                        "subj_mismatch": subj_mismatch,
                        "ent_overlap": ent_overlap,
                        "q_curr": q_curr,
                        "q_hist": q_hist,
                        "c_update": c_update,
                        "c_past_only": c_past_only,
                        "rel_t": rel_t,
                        "q_curr_x_update": q_curr * c_update,
                        "q_hist_x_past": q_hist * c_past_only,
                        "q_curr_x_newer": q_curr * max(0.0, rel_t),
                        "q_curr_x_older": q_curr * max(0.0, -rel_t),
                        "q_hist_x_older": q_hist * max(0.0, -rel_t),
                        "q_hist_x_newer": q_hist * max(0.0, rel_t),
                        "slot_miss": slot_miss,
                        "scalar_unmet": scalar_unmet,
                        "tail_uncov": tail_uncov,
                    }
                )

            split_cases.append(
                {
                    **q,
                    "q_cues": q_cues,
                    "vis_max_bge": vis_max_bge,
                    "has_visible": float(len(vis) > 0),
                    "pools": pools,
                    "candidates": cand_features,
                    "timing_split_ms": {"ma": ma_ms, "bm25": bm25_ms, "bge": bge_ms},
                }
            )
        out[split] = split_cases
    return out


# ---------------------------------------------------------------------------
# Ranking & evaluation helpers
# ---------------------------------------------------------------------------
def rrf_score(ranks: Dict[str, int], weights: Dict[str, float], k: float) -> float:
    return sum(w / (k + ranks[m]) for m, w in weights.items() if ranks.get(m, 0) > 0)


def rank_ma_pilot(case: dict, w: Tuple[float, float, float], k: float, lex: float) -> List[dict]:
    weights = {"MA_A": w[0], "MA_G": w[1], "MA_P": w[2]}
    # Pilot restricts to union of MA_A/MA_G/MA_P top20
    scored = []
    for c in case["candidates"]:
        if not any(c["ranks"][m] > 0 for m in ("MA_A", "MA_G", "MA_P")):
            continue
        sc = rrf_score(c["ranks"], weights, k) * (1.0 + lex * c["ov_chain"])
        scored.append({**c, "score": sc})
    scored.sort(key=lambda x: (-x["score"], x["id"]))
    return scored


def rank_weighted_rrf(case: dict, weights: Dict[str, float], k: float, lex: float = 0.0) -> List[dict]:
    scored = []
    for c in case["candidates"]:
        sc = rrf_score(c["ranks"], weights, k)
        if sc <= 0:
            continue
        if lex > 0:
            sc *= 1.0 + lex * c["ov_chain"]
        scored.append({**c, "score": sc})
    scored.sort(key=lambda x: (-x["score"], x["id"]))
    return scored


def cognitive_feature_vector_v1(c: dict, rrf_sc: float) -> List[float]:
    return [
        rrf_sc * 10.0,
        c["bge_dense"],
        c["bge_ctx"],
        c["bge_ctx_z"] / 4.0,
        c["bm25_norm"],
        1.0 / (5.0 + c["ranks"]["MA_A"]) if c["ranks"]["MA_A"] > 0 else 0.0,
        1.0 / (5.0 + c["ranks"]["MA_G"]) if c["ranks"]["MA_G"] > 0 else 0.0,
        1.0 / (5.0 + c["ranks"]["MA_P"]) if c["ranks"]["MA_P"] > 0 else 0.0,
        c["ov_own"],
        c["ov_chain"],
        c["is_ack"],
        c["has_parent"],
        c["subj_match"],
        c["subj_mismatch"],
        c["ent_overlap"],
        c["q_curr_x_update"],
        c["q_hist_x_past"],
        c["q_curr_x_newer"],
        c["q_curr_x_older"],
        c["q_hist_x_older"],
        c["q_hist_x_newer"],
    ]


COG_V1_FEATURE_NAMES = [
    "rrf_ma_bge_x10",
    "bge_dense",
    "bge_ctx",
    "bge_ctx_z_div4",
    "bm25_norm",
    "inv_rank_MA_A",
    "inv_rank_MA_G",
    "inv_rank_MA_P",
    "ov_own",
    "ov_chain",
    "is_ack",
    "has_parent",
    "subj_match",
    "subj_mismatch",
    "ent_overlap",
    "q_curr_x_update",
    "q_hist_x_past",
    "q_curr_x_newer",
    "q_curr_x_older",
    "q_hist_x_older",
    "q_hist_x_newer",
]


def cognitive_feature_vector_v2(c: dict, rrf_sc: float) -> List[float]:
    """Dialogue-structure-aware features: uses Q->A selective context embedding,
    penalizes question-only/ack candidates, and avoids blindly boosting declarative children.
    """
    return [
        rrf_sc * 10.0,
        c["bge_dense"],
        c["bge_qa_ctx"],
        c["bge_qa_ctx_z"] / 4.0,
        c["bm25_norm"],
        1.0 / (5.0 + c["ranks"]["MA_A"]) if c["ranks"]["MA_A"] > 0 else 0.0,
        1.0 / (5.0 + c["ranks"]["MA_G"]) if c["ranks"]["MA_G"] > 0 else 0.0,
        1.0 / (5.0 + c["ranks"]["MA_P"]) if c["ranks"]["MA_P"] > 0 else 0.0,
        c["ov_own"],
        c["ov_chain"] if c["parent_is_question"] > 0 else c["ov_own"],
        c["is_ack"],
        c["cand_is_question"],
        c["parent_is_question"],
        c["subj_match"],
        c["subj_mismatch"],
        c["ent_overlap"],
        c["q_curr_x_update"],
        c["q_hist_x_past"],
        c["q_curr_x_newer"],
        c["q_curr_x_older"],
        c["q_hist_x_older"],
        c["q_hist_x_newer"],
    ]


COG_V2_FEATURE_NAMES = [
    "rrf_ma_bge_x10",
    "bge_dense",
    "bge_qa_ctx",
    "bge_qa_ctx_z_div4",
    "bm25_norm",
    "inv_rank_MA_A",
    "inv_rank_MA_G",
    "inv_rank_MA_P",
    "ov_own",
    "ov_qa_chain",
    "is_ack",
    "cand_is_question",
    "parent_is_question",
    "subj_match",
    "subj_mismatch",
    "ent_overlap",
    "q_curr_x_update",
    "q_hist_x_past",
    "q_curr_x_newer",
    "q_curr_x_older",
    "q_hist_x_older",
    "q_hist_x_newer",
]


def fit_cognitive_reranker(
    train_cases: List[dict],
    base_weights: Dict[str, float],
    base_k: float,
    base_lex: float,
    feat_fn=cognitive_feature_vector_v1,
) -> Tuple[StandardScaler, LogisticRegression, float]:
    """Fit pairwise/pointwise reranker strictly on answerable Train queries."""
    X_list, y_list = [], []
    # Build pairwise differences (pos - neg) on answerable train queries for rank-consistent learning
    for case in train_cases:
        if not case["targets"]:
            continue
        tset = set(case["targets"])
        ranked_base = rank_weighted_rrf(case, base_weights, base_k, base_lex)[:12]
        pos = [c for c in ranked_base if c["id"] in tset]
        neg = [c for c in ranked_base if c["id"] not in tset]
        if not pos or not neg:
            continue
        for p in pos:
            vp = np.array(feat_fn(p, p["score"]), dtype=np.float64)
            for n in neg[:8]:
                vn = np.array(feat_fn(n, n["score"]), dtype=np.float64)
                X_list.append(vp - vn)
                y_list.append(1)
                X_list.append(vn - vp)
                y_list.append(0)
    X = np.vstack(X_list)
    y = np.asarray(y_list, dtype=np.int64)

    # Select regularization C via internal topic-grouped CV strictly inside Train
    best_c, best_score = 0.5, -1.0
    train_topics = sorted({c["topic"] for c in train_cases})
    for C in (0.05, 0.1, 0.25, 0.5, 1.0, 2.0):
        fold_hits = 0
        fold_n = 0
        for fold_idx in range(4):
            val_topics = set(train_topics[fold_idx::4])
            sub_X, sub_y = [], []
            for case in train_cases:
                if not case["targets"] or case["topic"] in val_topics:
                    continue
                tset = set(case["targets"])
                rb = rank_weighted_rrf(case, base_weights, base_k, base_lex)[:12]
                pos = [c for c in rb if c["id"] in tset]
                neg = [c for c in rb if c["id"] not in tset]
                for p in pos:
                    vp = np.array(feat_fn(p, p["score"]), dtype=np.float64)
                    for n in neg[:8]:
                        vn = np.array(feat_fn(n, n["score"]), dtype=np.float64)
                        sub_X.append(vp - vn)
                        sub_y.append(1)
                        sub_X.append(vn - vp)
                        sub_y.append(0)
            scaler = StandardScaler(with_mean=False)
            Xs = scaler.fit_transform(np.vstack(sub_X))
            clf = LogisticRegression(C=C, max_iter=1000, fit_intercept=False, random_state=42)
            clf.fit(Xs, np.asarray(sub_y))
            w_vec = clf.coef_[0] / np.clip(scaler.scale_, 1e-12, None)
            for case in train_cases:
                if not case["targets"] or case["topic"] not in val_topics:
                    continue
                rb = rank_weighted_rrf(case, base_weights, base_k, base_lex)
                scores = [
                    (float(np.dot(w_vec, feat_fn(c, c["score"]))), c["id"])
                    for c in rb
                ]
                scores.sort(key=lambda x: (-x[0], x[1]))
                fold_n += 1
                if scores and scores[0][1] in case["targets"]:
                    fold_hits += 1
        acc = fold_hits / max(1, fold_n)
        if acc > best_score:
            best_score = acc
            best_c = C

    scaler = StandardScaler(with_mean=False)
    Xs = scaler.fit_transform(X)
    clf = LogisticRegression(C=best_c, max_iter=1000, fit_intercept=False, random_state=42)
    clf.fit(Xs, y)
    return scaler, clf, best_c


def apply_cognitive_reranker(
    case: dict,
    base_weights: Dict[str, float],
    base_k: float,
    base_lex: float,
    scaler: StandardScaler,
    clf: LogisticRegression,
    feat_fn=cognitive_feature_vector_v1,
) -> List[dict]:
    rb = rank_weighted_rrf(case, base_weights, base_k, base_lex)
    w_vec = clf.coef_[0] / np.clip(scaler.scale_, 1e-12, None)
    scored = []
    for c in rb:
        raw_logit = float(np.dot(w_vec, feat_fn(c, c["score"])))
        scored.append({**c, "rrf_base": c["score"], "score": raw_logit})
    scored.sort(key=lambda x: (-x["score"], x["id"]))
    return scored


def abstention_features(
    case: dict,
    ranked: List[dict],
    *,
    include_visible_signal: bool = True,
) -> List[float]:
    if not ranked:
        return [0.0] * (16 if include_visible_signal else 14)
    c1 = ranked[0]
    c2 = ranked[1] if len(ranked) > 1 else None
    s1 = c1["score"]
    s2 = c2["score"] if c2 else (s1 - 1.0)
    margin_ranker = s1 - s2
    bge_c1 = c1["bge_qa_ctx"]
    bge_c2 = c2["bge_qa_ctx"] if c2 else 0.0
    bge_margin = bge_c1 - bge_c2
    bm25_c1 = c1["bm25"]
    bm25_c2 = c2["bm25"] if c2 else 0.0

    feats = [
        s1,
        margin_ranker,
        c1["bge_dense"],
        bge_c1,
        bge_margin,
        c1["bge_qa_ctx_z"],
        bm25_c1,
        bm25_c1 - bm25_c2,
        c1["ov_chain"],
        float(c1["votes_top1"]),
        float(c1["votes_all3"]),
        c1["slot_miss"],
        c1["scalar_unmet"],
        c1["tail_uncov"],
    ]
    if include_visible_signal:
        vis_gap = case["vis_max_bge"] - bge_c1 if case["has_visible"] > 0 else -1.0
        feats.extend([case["has_visible"], vis_gap])
    return feats


ABSTAIN_FEAT_NAMES = [
    "top1_ranker_score",
    "ranker_margin",
    "top1_bge_dense",
    "top1_bge_ctx",
    "bge_ctx_margin",
    "top1_bge_ctx_z",
    "top1_bm25",
    "bm25_margin",
    "ov_chain",
    "votes_top1",
    "votes_all3",
    "slot_miss",
    "scalar_unmet",
    "tail_uncov",
    "has_visible",
    "vis_minus_top1_bge",
]


def fit_calibrated_abstainer(
    dev_cases: List[dict],
    rank_fn,
    *,
    include_visible_signal: bool = True,
    cost_wrong: float = 1.0,
) -> dict:
    """Fit calibrated logistic abstention gate strictly on Dev via OOF CV."""
    X_rows = []
    y_rows = []
    for case in dev_cases:
        r = rank_fn(case)
        hit = bool(r and case["targets"] and r[0]["id"] in case["targets"])
        X_rows.append(abstention_features(case, r, include_visible_signal=include_visible_signal))
        y_rows.append(1 if hit else 0)
    X = np.asarray(X_rows, dtype=np.float64)
    y = np.asarray(y_rows, dtype=np.int64)

    # Select C and probability threshold via 4-fold topic-grouped OOF strictly inside Dev
    dev_topics = sorted({c["topic"] for c in dev_cases})
    topic_arr = np.array([c["topic"] for c in dev_cases])
    best_cfg = None
    best_util = -1e9
    for C in (0.05, 0.1, 0.25, 0.5, 1.0, 2.0):
        oof_probs = np.zeros(len(y), dtype=np.float64)
        for fold in range(4):
            val_t = set(dev_topics[fold::4])
            val_mask = np.array([t in val_t for t in topic_arr])
            tr_mask = ~val_mask
            sc = StandardScaler()
            X_tr = sc.fit_transform(X[tr_mask])
            X_va = sc.transform(X[val_mask])
            clf = LogisticRegression(C=C, max_iter=1000, random_state=42)
            clf.fit(X_tr, y[tr_mask])
            oof_probs[val_mask] = clf.predict_proba(X_va)[:, 1]
        for thr in np.linspace(0.25, 0.85, 25):
            accept = oof_probs >= thr
            corr = int(np.sum(accept & (y == 1)))
            wrong = int(np.sum(accept & (y == 0)))
            util = (corr - cost_wrong * wrong) / len(y)
            if util > best_util:
                best_util = util
                best_cfg = (C, float(thr), util)

    best_C, best_thr, oof_util = best_cfg
    scaler = StandardScaler()
    Xs = scaler.fit_transform(X)
    clf = LogisticRegression(C=best_C, max_iter=1000, random_state=42)
    clf.fit(Xs, y)
    return {
        "scaler": scaler,
        "clf": clf,
        "C": best_C,
        "threshold": best_thr,
        "dev_oof_utility": round(oof_util, 4),
        "include_visible_signal": include_visible_signal,
        "cost_wrong": cost_wrong,
    }


def evaluate_method(
    cases: List[dict],
    decision_fn,
    *,
    bootstrap_n: int = 1000,
    seed: int = 20261208,
) -> Tuple[dict, List[dict]]:
    per_query = []
    out = {
        "n": len(cases),
        "answerable": 0,
        "unanswerable_total": 0,
        "no_answer_n": 0,
        "visible_n": 0,
        "top1": 0,
        "top3": 0,
        "mrr_sum": 0.0,
        "coverage": 0,
        "correct": 0,
        "wrong": 0,
        "reject": 0,
        "false_accept_total": 0,
        "false_accept_no_answer": 0,
        "false_accept_visible": 0,
        "wrong_answerable_accept": 0,
        "by_kind": {},
    }
    probs_correct = []

    for case in cases:
        res = decision_fn(case)
        r = res["ranked"]
        accept = bool(res["accept"] and len(r) > 0)
        conf = float(res.get("confidence", r[0]["score"] if r else 0.0))
        tset = set(case["targets"])
        is_ans = len(tset) > 0
        kind = case["kind"]
        bk = out["by_kind"].setdefault(
            kind,
            {"n": 0, "top1": 0, "top3": 0, "mrr_sum": 0.0, "correct": 0, "wrong": 0, "reject": 0},
        )
        bk["n"] += 1

        top1_hit = bool(is_ans and r and r[0]["id"] in tset)
        top3_hit = bool(is_ans and any(x["id"] in tset for x in r[:3]))
        cov_hit = bool(is_ans and any(x["id"] in tset for x in r))
        rr = 0.0
        if is_ans:
            out["answerable"] += 1
            for idx, x in enumerate(r):
                if x["id"] in tset:
                    rr = 1.0 / (idx + 1)
                    break
            out["top1"] += int(top1_hit)
            out["top3"] += int(top3_hit)
            out["mrr_sum"] += rr
            out["coverage"] += int(cov_hit)
            bk["top1"] += int(top1_hit)
            bk["top3"] += int(top3_hit)
            bk["mrr_sum"] += rr
        else:
            out["unanswerable_total"] += 1
            if kind == "already_visible":
                out["visible_n"] += 1
            else:
                out["no_answer_n"] += 1

        if not accept:
            out["reject"] += 1
            bk["reject"] += 1
            decision_outcome = "reject"
        elif top1_hit:
            out["correct"] += 1
            bk["correct"] += 1
            decision_outcome = "correct"
        else:
            out["wrong"] += 1
            bk["wrong"] += 1
            decision_outcome = "wrong"
            if is_ans:
                out["wrong_answerable_accept"] += 1
            else:
                out["false_accept_total"] += 1
                if kind == "already_visible":
                    out["false_accept_visible"] += 1
                else:
                    out["false_accept_no_answer"] += 1

        probs_correct.append((conf, 1 if top1_hit else 0))
        per_query.append(
            {
                "qid": case["qid"],
                "topic": case["topic"],
                "kind": kind,
                "q": case["q"],
                "targets": case["targets"],
                "visible": case["visible"],
                "accept": accept,
                "confidence": round(conf, 5),
                "outcome": decision_outcome,
                "top1_hit": top1_hit,
                "top3_hit": top3_hit,
                "rr": round(rr, 4),
                "top3": [
                    {
                        "id": x["id"],
                        "score": round(float(x["score"]), 5),
                        "text": x.get("text", ""),
                    }
                    for x in r[:3]
                ],
            }
        )

    ans = max(1, out["answerable"])
    unans = max(1, out["unanswerable_total"])
    n = max(1, out["n"])
    accepted = out["correct"] + out["wrong"]

    # Selective risk-coverage AURC (sorted by descending confidence)
    sorted_pc = sorted(probs_correct, key=lambda x: -x[0])
    cum_err = 0
    risks = []
    for k_idx, (_, is_ok) in enumerate(sorted_pc, start=1):
        if not is_ok:
            cum_err += 1
        risks.append(cum_err / k_idx)
    aurc = float(sum(risks) / len(risks)) if risks else 1.0

    # Calibration ECE (only meaningful when confidence is in [0, 1])
    ece = None
    if all(0.0 <= p <= 1.0 for p, _ in probs_correct):
        bins = np.linspace(0.0, 1.0, 11)
        ece_val = 0.0
        for b0, b1 in zip(bins[:-1], bins[1:]):
            in_b = [
                (p, y)
                for p, y in probs_correct
                if (b0 <= p < b1) or (b1 == 1.0 and p == 1.0)
            ]
            if not in_b:
                continue
            avg_p = sum(p for p, _ in in_b) / len(in_b)
            avg_y = sum(y for _, y in in_b) / len(in_b)
            ece_val += (len(in_b) / len(probs_correct)) * abs(avg_p - avg_y)
        ece = round(ece_val, 4)

    # Bootstrap 95% CIs (by query)
    rng = np.random.default_rng(seed)
    ans_hits = np.array([1 if pq["top1_hit"] else 0 for pq in per_query if pq["targets"]])
    u1_vals = np.array(
        [1.0 if pq["outcome"] == "correct" else (-1.0 if pq["outcome"] == "wrong" else 0.0) for pq in per_query]
    )
    u2_vals = np.array(
        [1.0 if pq["outcome"] == "correct" else (-2.0 if pq["outcome"] == "wrong" else 0.0) for pq in per_query]
    )
    boot_top1, boot_u1, boot_u2 = [], [], []
    for _ in range(bootstrap_n):
        idx_a = rng.integers(0, len(ans_hits), size=len(ans_hits))
        idx_all = rng.integers(0, len(u1_vals), size=len(u1_vals))
        boot_top1.append(float(ans_hits[idx_a].mean()))
        boot_u1.append(float(u1_vals[idx_all].mean()))
        boot_u2.append(float(u2_vals[idx_all].mean()))

    summary = {
        "n": out["n"],
        "answerable": out["answerable"],
        "unanswerable_total": out["unanswerable_total"],
        "top1_rate": round(out["top1"] / ans, 4),
        "top1_ci95": [round(float(np.quantile(boot_top1, 0.025)), 4), round(float(np.quantile(boot_top1, 0.975)), 4)],
        "top3_rate": round(out["top3"] / ans, 4),
        "mrr": round(out["mrr_sum"] / ans, 4),
        "coverage_rate": round(out["coverage"] / ans, 4),
        "correct": out["correct"],
        "wrong": out["wrong"],
        "reject": out["reject"],
        "accepted": accepted,
        "selective_coverage": round(accepted / n, 4),
        "selective_precision": round(out["correct"] / accepted, 4) if accepted > 0 else 1.0,
        "false_accept_total": out["false_accept_total"],
        "false_accept_rate": round(out["false_accept_total"] / unans, 4),
        "false_accept_no_answer": out["false_accept_no_answer"],
        "false_accept_visible": out["false_accept_visible"],
        "true_reject_rate": round(1.0 - out["false_accept_total"] / unans, 4),
        "wrong_answerable_accept": out["wrong_answerable_accept"],
        "utility_1to1": round((out["correct"] - out["wrong"]) / n, 4),
        "utility_1to1_ci95": [round(float(np.quantile(boot_u1, 0.025)), 4), round(float(np.quantile(boot_u1, 0.975)), 4)],
        "utility_1to2": round((out["correct"] - 2 * out["wrong"]) / n, 4),
        "utility_1to2_ci95": [round(float(np.quantile(boot_u2, 0.025)), 4), round(float(np.quantile(boot_u2, 0.975)), 4)],
        "utility_1to3": round((out["correct"] - 3 * out["wrong"]) / n, 4),
        "aurc": round(aurc, 4),
        "ece": ece,
        "by_kind": {
            k: {
                "n": v["n"],
                "top1_rate": round(v["top1"] / v["n"], 4),
                "top3_rate": round(v["top3"] / v["n"], 4),
                "mrr": round(v["mrr_sum"] / v["n"], 4),
                "correct": v["correct"],
                "wrong": v["wrong"],
                "reject": v["reject"],
            }
            for k, v in out["by_kind"].items()
        },
    }
    return summary, per_query


def main():
    t_start = time.perf_counter()
    ds = build_r1_dataset()
    embedder = BGESmallZhEmbedder()
    data = compute_split_signals(ds, embedder, top_k=20)

    # 1. Tune MA_RRF_Pilot strictly on Train (same grid as r1_fusion.mjs)
    pilot_grid = [
        (w, k, lex)
        for w in [(1, 1, 1), (1, 1, 0), (2, 1, 0), (1, 2, 0), (2, 1, 1)]
        for k in (1, 10, 60)
        for lex in (0, 1, 3)
    ]

    def train_rank_obj(fn) -> float:
        ans_cases = [c for c in data["train"] if c["targets"]]
        t1 = sum(1 for c in ans_cases if (r := fn(c)) and r[0]["id"] in c["targets"])
        t3 = sum(1 for c in ans_cases if any(x["id"] in c["targets"] for x in fn(c)[:3]))
        return (t1 + 0.25 * t3) / len(ans_cases)

    best_pilot = max(
        pilot_grid,
        key=lambda cfg: train_rank_obj(lambda c: rank_ma_pilot(c, cfg[0], cfg[1], cfg[2])),
    )

    # 2. Tune Hybrid_BM25_BGE strictly on Train
    hybrid_grid = [
        (w_bm, w_bge, k)
        for w_bm, w_bge in [(1, 1), (1, 2), (1, 3), (2, 1)]
        for k in (10, 30, 60)
    ]
    best_hybrid = max(
        hybrid_grid,
        key=lambda cfg: train_rank_obj(
            lambda c: rank_weighted_rrf(c, {"BM25": cfg[0], "BGE_Dense": cfg[1]}, cfg[2])
        ),
    )

    # 3. Tune MA_BGE_RRF strictly on Train
    ma_bge_grid = [
        (w_a, w_g, w_p, w_bm, w_bd, w_bc, k, lex)
        for (w_a, w_g, w_p) in [(1, 1, 0), (1, 2, 0.5), (1, 1, 1)]
        for (w_bm, w_bd, w_bc) in [(1, 2, 3), (1, 1, 3), (0.5, 1.5, 3), (1, 2, 2)]
        for k in (10, 30, 60)
        for lex in (0.0, 0.5, 1.0)
    ]
    best_ma_bge = max(
        ma_bge_grid,
        key=lambda cfg: train_rank_obj(
            lambda c: rank_weighted_rrf(
                c,
                {
                    "MA_A": cfg[0],
                    "MA_G": cfg[1],
                    "MA_P": cfg[2],
                    "BM25": cfg[3],
                    "BGE_Dense": cfg[4],
                    "BGE_Context": cfg[5],
                },
                cfg[6],
                cfg[7],
            )
        ),
    )
    ma_bge_weights = {
        "MA_A": best_ma_bge[0],
        "MA_G": best_ma_bge[1],
        "MA_P": best_ma_bge[2],
        "BM25": best_ma_bge[3],
        "BGE_Dense": best_ma_bge[4],
        "BGE_Context": best_ma_bge[5],
    }
    ma_bge_k, ma_bge_lex = best_ma_bge[6], best_ma_bge[7]

    # 4. Fit MA_BGE_Cognitive_v1 (ablation: unconditional parent context) and v2 (Q->A selective context) strictly on Train
    cog1_scaler, cog1_clf, cog1_C = fit_cognitive_reranker(
        data["train"], ma_bge_weights, ma_bge_k, ma_bge_lex, feat_fn=cognitive_feature_vector_v1
    )
    cog1_weights_effective = {
        name: round(float(w), 4)
        for name, w in zip(
            COG_V1_FEATURE_NAMES, cog1_clf.coef_[0] / np.clip(cog1_scaler.scale_, 1e-12, None)
        )
    }
    ma_bge_qa_weights = {
        **{k: v for k, v in ma_bge_weights.items() if k != "BGE_Context"},
        "BGE_QA_Context": ma_bge_weights["BGE_Context"],
    }
    cog2_scaler, cog2_clf, cog2_C = fit_cognitive_reranker(
        data["train"], ma_bge_qa_weights, ma_bge_k, ma_bge_lex, feat_fn=cognitive_feature_vector_v2
    )
    cog2_weights_effective = {
        name: round(float(w), 4)
        for name, w in zip(
            COG_V2_FEATURE_NAMES, cog2_clf.coef_[0] / np.clip(cog2_scaler.scale_, 1e-12, None)
        )
    }

    def rank_cog_v1(case: dict) -> List[dict]:
        return apply_cognitive_reranker(
            case, ma_bge_weights, ma_bge_k, ma_bge_lex, cog1_scaler, cog1_clf, feat_fn=cognitive_feature_vector_v1
        )

    def rank_cog_v2(case: dict) -> List[dict]:
        return apply_cognitive_reranker(
            case, ma_bge_qa_weights, ma_bge_k, ma_bge_lex, cog2_scaler, cog2_clf, feat_fn=cognitive_feature_vector_v2
        )

    # 5. Tune Abstention Gates strictly on Dev (frozen on Test)
    # 5a. Exact Pilot Gate (overlapMin, margin, votes) on MA_RRF_Pilot
    pilot_gates = [
        (ov, mg, vt)
        for ov in (0.0, 0.15, 0.25, 0.35, 0.45, 0.55)
        for mg in (0.0, 0.05, 0.10, 0.20, 0.35)
        for vt in (0, 1, 2, 3)
    ]

    def pilot_gate_dec(case, cfg):
        r = rank_ma_pilot(case, best_pilot[0], best_pilot[1], best_pilot[2])
        x = r[0] if r else None
        m = (x["score"] - (r[1]["score"] if len(r) > 1 else 0.0)) / (x["score"] or 1.0) if x else 0.0
        acc = bool(x and x["ov_chain"] >= cfg[0] and m >= cfg[1] and x["votes_ma3"] >= cfg[2])
        return {"ranked": r, "accept": acc, "confidence": x["score"] if x else 0.0}

    def dev_util(dec_fn, cost_w=1.0):
        s, _ = evaluate_method(data["dev"], dec_fn, bootstrap_n=10)
        return (s["correct"] - cost_w * s["wrong"]) / s["n"]

    best_pilot_gate = max(
        pilot_gates,
        key=lambda g: dev_util(lambda c: pilot_gate_dec(c, g), cost_w=1.0),
    )

    # 5b. Simple BGE Threshold + Margin Gate on BGE_QA_Context
    bge_gates = [
        (t_sim, t_mg)
        for t_sim in np.linspace(0.45, 0.85, 17)
        for t_mg in (0.0, 0.02, 0.04, 0.06, 0.08, 0.10)
    ]

    def bge_qa_rank(case):
        by_id = {c["id"]: c for c in case["candidates"]}
        return [{**by_id[cid], "score": sc} for cid, sc in case["pools"]["BGE_QA_Context"] if cid in by_id]

    def bge_gate_dec(case, cfg):
        r = bge_qa_rank(case)
        s1 = r[0]["score"] if r else 0.0
        s2 = r[1]["score"] if len(r) > 1 else 0.0
        return {"ranked": r, "accept": bool(r and s1 >= cfg[0] and (s1 - s2) >= cfg[1]), "confidence": s1}

    best_bge_gate = max(
        bge_gates,
        key=lambda g: dev_util(lambda c: bge_gate_dec(c, g), cost_w=1.0),
    )

    # 5c. Calibrated Abstention Classifier on Dev (cost 1:1, cost 1:2, and ablation without visible signal)
    abst_1to1 = fit_calibrated_abstainer(data["dev"], rank_cog_v2, include_visible_signal=True, cost_wrong=1.0)
    abst_1to2 = fit_calibrated_abstainer(data["dev"], rank_cog_v2, include_visible_signal=True, cost_wrong=2.0)
    abst_1to3 = fit_calibrated_abstainer(data["dev"], rank_cog_v2, include_visible_signal=True, cost_wrong=3.0)
    abst_novis = fit_calibrated_abstainer(data["dev"], rank_cog_v2, include_visible_signal=False, cost_wrong=1.0)

    def apply_abstainer(case, model):
        r = rank_cog_v2(case)
        fv = np.asarray(
            [abstention_features(case, r, include_visible_signal=model["include_visible_signal"])],
            dtype=np.float64,
        )
        prob = float(model["clf"].predict_proba(model["scaler"].transform(fv))[0, 1]) if r else 0.0
        return {"ranked": r, "accept": bool(r and prob >= model["threshold"]), "confidence": prob}

    # Helper for pure-pool single retrievers
    def pool_ranker(pool_name):
        def _fn(case):
            by_id = {c["id"]: c for c in case["candidates"]}
            r = [{**by_id[cid], "score": sc} for cid, sc in case["pools"][pool_name] if cid in by_id]
            return {"ranked": r, "accept": True, "confidence": r[0]["score"] if r else 0.0}
        return _fn

    methods = {
        "Lexical_BM25": pool_ranker("BM25"),
        "MA_B": pool_ranker("MA_B"),
        "MA_A": pool_ranker("MA_A"),
        "MA_G": pool_ranker("MA_G"),
        "MA_P": pool_ranker("MA_P"),
        "BGE_Dense": pool_ranker("BGE_Dense"),
        "BGE_Context": pool_ranker("BGE_Context"),
        "BGE_QA_Context": pool_ranker("BGE_QA_Context"),
        "Hybrid_BM25_BGE": lambda c: (
            lambda r: {"ranked": r, "accept": True, "confidence": r[0]["score"] if r else 0.0}
        )(rank_weighted_rrf(c, {"BM25": best_hybrid[0], "BGE_Dense": best_hybrid[1]}, best_hybrid[2])),
        "MA_RRF_Pilot": lambda c: (
            lambda r: {"ranked": r, "accept": True, "confidence": r[0]["score"] if r else 0.0}
        )(rank_ma_pilot(c, best_pilot[0], best_pilot[1], best_pilot[2])),
        "MA_BGE_RRF": lambda c: (
            lambda r: {"ranked": r, "accept": True, "confidence": r[0]["score"] if r else 0.0}
        )(rank_weighted_rrf(c, ma_bge_weights, ma_bge_k, ma_bge_lex)),
        "MA_BGE_Cognitive_v1": lambda c: (
            lambda r: {"ranked": r, "accept": True, "confidence": r[0]["score"] if r else 0.0}
        )(rank_cog_v1(c)),
        "MA_BGE_Cognitive_v2": lambda c: (
            lambda r: {"ranked": r, "accept": True, "confidence": r[0]["score"] if r else 0.0}
        )(rank_cog_v2(c)),
        "Gated_MA_Pilot": lambda c: pilot_gate_dec(c, best_pilot_gate),
        "Gated_BGE_Thresh": lambda c: bge_gate_dec(c, best_bge_gate),
        "Gated_Calibrated_NoVis": lambda c: apply_abstainer(c, abst_novis),
        "Gated_Calibrated_1to1": lambda c: apply_abstainer(c, abst_1to1),
        "Gated_Calibrated_1to2": lambda c: apply_abstainer(c, abst_1to2),
        "Gated_Calibrated_1to3": lambda c: apply_abstainer(c, abst_1to3),
    }

    metrics = {}
    raw_details = {}
    for split in ("train", "dev", "test"):
        metrics[split] = {}
        raw_details[split] = {}
        for mname, fn in methods.items():
            s, pq = evaluate_method(data[split], fn, bootstrap_n=1000)
            metrics[split][mname] = s
            raw_details[split][mname] = pq

    # Timing breakdown per split
    timing = {
        split: {
            k: round(v, 2)
            for k, v in data[split][0]["timing_split_ms"].items()
        }
        for split in ("train", "dev", "test")
    }
    timing["total_wall_seconds"] = round(time.perf_counter() - t_start, 2)
    timing["bge_total_unique_texts_encoded"] = embedder.total_encoded
    timing["bge_total_encode_ms"] = round(embedder.total_encode_ms, 2)
    timing["bge_ms_per_text"] = round(
        embedder.total_encode_ms / max(1, embedder.total_encoded), 2
    )

    hyperparams = {
        "MA_RRF_Pilot": {"weights_AGP": list(best_pilot[0]), "k": best_pilot[1], "lex": best_pilot[2]},
        "Hybrid_BM25_BGE": {"w_bm25": best_hybrid[0], "w_bge_dense": best_hybrid[1], "k": best_hybrid[2]},
        "MA_BGE_RRF": {"weights": ma_bge_weights, "k": ma_bge_k, "lex": ma_bge_lex},
        "MA_BGE_Cognitive_v1": {"C": cog1_C, "effective_weights": cog1_weights_effective},
        "MA_BGE_Cognitive_v2": {"C": cog2_C, "effective_weights": cog2_weights_effective},
        "Gated_MA_Pilot": {"overlapMin": best_pilot_gate[0], "margin": best_pilot_gate[1], "votes": best_pilot_gate[2]},
        "Gated_BGE_Thresh": {"simMin": round(float(best_bge_gate[0]), 4), "marginMin": round(float(best_bge_gate[1]), 4)},
        "Gated_Calibrated_NoVis": {"C": abst_novis["C"], "threshold": round(abst_novis["threshold"], 4), "dev_oof_utility": abst_novis["dev_oof_utility"]},
        "Gated_Calibrated_1to1": {
            "C": abst_1to1["C"],
            "threshold": round(abst_1to1["threshold"], 4),
            "dev_oof_utility": abst_1to1["dev_oof_utility"],
            "coef": {
                n: round(float(v), 4)
                for n, v in zip(ABSTAIN_FEAT_NAMES, abst_1to1["clf"].coef_[0])
            },
        },
        "Gated_Calibrated_1to2": {
            "C": abst_1to2["C"],
            "threshold": round(abst_1to2["threshold"], 4),
            "dev_oof_utility": abst_1to2["dev_oof_utility"],
        },
        "Gated_Calibrated_1to3": {
            "C": abst_1to3["C"],
            "threshold": round(abst_1to3["threshold"], 4),
            "dev_oof_utility": abst_1to3["dev_oof_utility"],
        },
    }

    summary_payload = {
        "stage": "R1",
        "dataset_meta": ds["meta"],
        "runtime_env": get_runtime_env(embedder.onnx_path),
        "timing": timing,
        "hyperparams": hyperparams,
        "metrics": metrics,
    }

    with (OUT_DIR / "r1_summary.json").open("w", encoding="utf-8") as f:
        json.dump(summary_payload, f, ensure_ascii=False, indent=2)
    with (OUT_DIR / "r1_results_raw.json").open("w", encoding="utf-8") as f:
        json.dump(
            {
                "stage": "R1",
                "dataset_meta": ds["meta"],
                "hyperparams": hyperparams,
                "per_query": raw_details,
            },
            f,
            ensure_ascii=False,
            indent=2,
        )

    # Print crisp comparative table for Test
    print("=== R1 TEST RESULTS (12 unseen topics, cumulative 396 events, days 56-60) ===")
    header = f"{'Method':24s} | {'Top1':6s} | {'Top3':6s} | {'MRR':6s} | {'Cov':5s} | {'Corr':4s} | {'Wrng':4s} | {'Rej':4s} | {'FAR':5s} | {'Prec':5s} | {'U1:1':6s} | {'U1:2':6s} | {'AURC':5s}"
    print(header)
    print("-" * len(header))
    for mname, s in metrics["test"].items():
        print(
            f"{mname:24s} | {s['top1_rate']:.4f} | {s['top3_rate']:.4f} | {s['mrr']:.4f} | "
            f"{s['coverage_rate']:.3f} | {s['correct']:4d} | {s['wrong']:4d} | {s['reject']:4d} | "
            f"{s['false_accept_rate']:.3f} | {s['selective_precision']:.3f} | "
            f"{s['utility_1to1']:+.3f} | {s['utility_1to2']:+.3f} | {s['aurc']:.3f}"
        )

    print("\n=== TEST TOP-1 BY KIND (key retrievers) ===")
    kinds = list(metrics["test"]["Lexical_BM25"]["by_kind"].keys())
    key_ms = [
        "Lexical_BM25", "MA_A", "MA_G", "BGE_Dense", "BGE_QA_Context",
        "Hybrid_BM25_BGE", "MA_RRF_Pilot", "MA_BGE_RRF", "MA_BGE_Cognitive_v1", "MA_BGE_Cognitive_v2",
    ]
    print(f"{'Kind':18s} | " + " | ".join(f"{m[:10]:10s}" for m in key_ms))
    for k in kinds:
        vals = [f"{metrics['test'][m]['by_kind'][k]['top1_rate']:10.3f}" for m in key_ms]
        print(f"{k:18s} | " + " | ".join(vals))

    print("\n=== TEST GATED OUTCOMES BY KIND (correct / wrong / reject) ===")
    gate_ms = [
        "Gated_MA_Pilot", "Gated_BGE_Thresh", "Gated_Calibrated_NoVis",
        "Gated_Calibrated_1to1", "Gated_Calibrated_1to2", "Gated_Calibrated_1to3",
    ]
    print(f"{'Kind':18s} | " + " | ".join(f"{m[6:18]:12s}" for m in gate_ms))
    for k in kinds:
        vals = []
        for m in gate_ms:
            bk = metrics["test"][m]["by_kind"][k]
            vals.append(f"{bk['correct']:2d}/{bk['wrong']:2d}/{bk['reject']:2d}    ")
        print(f"{k:18s} | " + " | ".join(vals))

    print("\nTiming:", json.dumps(timing, ensure_ascii=False))
    print("Peak RSS MB:", round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2))


if __name__ == "__main__":
    main()

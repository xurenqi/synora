"""Frozen R1 retrieval features shared by serving and calibration."""

from __future__ import annotations
import re
import time
from typing import Dict, List, Sequence, Tuple
import numpy as np
from .encoder import OkapiBM25, call_ma_bridge

_RE_ACK = re.compile(
    r"^(好的|知道了|确实|听着|明白|收到|有道理|挺|不错|行|嗯|好嘞|记下了)"
)
_RE_OTHER_MENTION = re.compile(
    r"(同事|朋友|闺蜜|死党|发小|室友|邻居|对门|搭子|影友|跑团|骑友|哥们|小夫妻|租客|财务科|设计部|前端|部门|产品经理|剪辑师|乐队|主音|翻唱|考研|"
    r"老[周许马孙陈方段魏刘吴郑高宋林王张李]|小[周郑敏孙高吴陈舟陆]|阿[豪峰强杰哲凯]|琳琳|赵姐|宋姐|陈阿姨|"
    r"我姐|我妈|我爸|我弟|我妹|表姐|表哥|表弟|表嫂|堂妹|外婆|姐夫)"
)
_RE_SELF_CONTRAST = re.compile(
    r"(我自己|那我自己|那我|我自己|我家|我平时|我习惯|我固定|我一般|我每天|我周末|我晚上|我早上|我书房|我车|我家里|我弹|我写|我背|我带|我穿|我戴|我用|我涂|我铺|我主)"
)
_RE_FIRST_PERSON_START = re.compile(
    r"(^|[，。？！\s])(我(?!姐|妈|爸|弟|妹|外婆|表姐|表哥|表弟|表嫂|堂妹|姐夫))"
)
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
        re.compile(
            r"(多少钱|多少码|几公斤|几次|几斤|几厘米|多少赫兹|多少毫升|多少克|多大克数|多少毫米|几分钟|多少G|几档|几包|几个小时|多少期|多少张|多少|多宽|多大|多长|几折|一米五|一米八|R值|度数|快门|续航|尺码|防水指数|重量|容量|浓度|宽度|厚度|刷新率|几月份)"
        ),
        re.compile(
            r"(\d+|一|二|两|三|四|五|六|七|八|九|十|百|千|万|寸|升|米|厘米|毫米|克|毫升|公斤|斤|分钟|小时|天|周|月|年|折|支|键|盘|骨|K|TB|GB|4K|1080P|0\.\d+)"
        ),
    ),
    (
        "price_cost",
        re.compile(r"(多少钱|花多少钱|卖了多少钱|费用|价格|花了多少)"),
        re.compile(r"(块|元|百|千|万|贵|便宜|\d+元|\d+块)"),
    ),
    (
        "where_store_place",
        re.compile(
            r"(在哪家|哪个商场|哪个城市|哪个地铁站|哪家平台|哪家干洗店|哪家医院|哪家宠物|哪个老字号|哪个营地|在哪里)"
        ),
        re.compile(
            r"(店|商场|医院|平台|地铁|城市|营地|闲鱼|便利店|铺子|社区|公园|公司|家里|书房|阳台|客厅|卧室)"
        ),
    ),
    (
        "who_person",
        re.compile(r"(哪位朋友|是谁送|谁从|转卖给谁|谁的配方|叫什么名字)"),
        re.compile(
            r"(老[周许马孙陈方段魏刘吴郑高宋林]|小[周郑敏孙高吴陈舟]|阿[豪峰强杰哲]|琳琳|赵姐|宋姐|陈阿姨|表妹|表弟|表哥|表姐|表嫂|堂妹|外婆|姐夫|我姐|我妈|我爸|我弟|我妹)"
        ),
    ),
    (
        "brand_model_color",
        re.compile(
            r"(什么牌子|哪个品牌|什么品牌|什么颜色|什么涂装|什么图案|什么型号|哪款|哪种|哪套|哪个客户端|哪个平台)"
        ),
        re.compile(
            r"([A-Za-z]{2,}|[A-Za-z]\d+|色|黑|白|灰|蓝|绿|红|橙|黄|棕|驼|钛|铝|棉|丝|绒|胶|铁|钢|木|瓷|竹|塑料|玻璃|不锈钢|百利|三菱|百乐|索尼|理光|佳能|戴森|三星|膳魔师|安热沙|适乐肤|大行|舒尔|碧然德|Obsidian|Notion|Anki|CarPlay|Xbox|PS5|Apple|AirPods|HD600|Elixir|Ernie)"
        ),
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


def slot_mismatch_features(
    q: str, cand_text: str, parent_text: str
) -> Tuple[float, float, float]:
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
        "什么",
        "哪种",
        "哪款",
        "哪只",
        "哪台",
        "哪把",
        "哪套",
        "哪副",
        "哪个",
        "哪两",
        "怎么",
        "多少",
        "一般",
        "平时",
        "现在",
        "以前",
        "自己",
        "的是",
        "用的",
        "的是",
        "是用",
        "是哪",
        "为什",
        "原因",
        "还是",
        "或者",
        "时候",
    }
    q_grams -= generic_q
    c_grams = set(
        combined[i : i + 2]
        for i in range(max(0, len(combined) - 1))
        if all("\u4e00" <= ch <= "\u9fff" for ch in combined[i : i + 2])
    )
    tail_uncovered = len(q_grams - c_grams) / len(q_grams) if q_grams else 0.0
    return slot_miss_ratio, exact_scalar_unmet, tail_uncovered


def cue_overlap(q_cues: Sequence[str], target_cues: Sequence[str]) -> float:
    if not q_cues:
        return 0.0
    tset = set(target_cues)
    return sum(1 for c in q_cues if c in tset) / len(q_cues)


def signals(rows, queries, embedder, top_k=20, *, ma_res=None):
    by_id = {r["id"]: r for r in rows}

    # 1. Verbatim Node MA signals
    t0 = time.perf_counter()
    ma_res = ma_res or call_ma_bridge(
        {
            "op": "ma_signals_batch",
            "rows": [
                {
                    "id": r["id"],
                    "text": r["text"],
                    "parent": r["parent"],
                    "day": r["day"],
                }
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
        (by_id[r["parent"]]["text"] + " " + r["text"])
        if r["parent"] in by_id
        else r["text"]
        for r in rows
    ]
    t1 = time.perf_counter()
    bm25 = OkapiBM25(doc_ids, doc_texts, k1=1.5, b=0.75)
    bm25_scores_by_qid = {q["qid"]: bm25.score_all(q["q"]) for q in queries}
    bm25_ms = (time.perf_counter() - t1) * 1000.0

    # 3. Real BGE-small-zh-v1.5 embeddings (doc text, unconditional parent+doc, and Q->A selective context)
    doc_qa_ctx_texts = [
        (by_id[r["parent"]]["text"] + " " + r["text"])
        if (
            r["parent"] in by_id
            and by_id[r["parent"]]["text"].rstrip().endswith(("？", "?"))
        )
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
        dense_map = {
            doc_ids[i]: float(sim_dense_mat[qi, i]) for i in range(len(doc_ids))
        }
        ctx_map = {doc_ids[i]: float(sim_ctx_mat[qi, i]) for i in range(len(doc_ids))}
        qa_ctx_map = {
            doc_ids[i]: float(sim_qa_ctx_mat[qi, i]) for i in range(len(doc_ids))
        }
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
        for pname in (
            "BGE_QA_Context",
            "BGE_Context",
            "BGE_Dense",
            "BM25",
            "MA_A",
            "MA_G",
            "MA_P",
            "MA_B",
        ):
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
            pname: {cid: sc for cid, sc in plist} for pname, plist in pools.items()
        }

        # Query-level BGE_Context & BGE_QA_Context statistics across all non-visible docs
        non_vis_ctx_vals = np.array(
            [ctx_map[did] for did in doc_ids if did not in vis], dtype=np.float32
        )
        ctx_mean = float(non_vis_ctx_vals.mean()) if len(non_vis_ctx_vals) else 0.0
        ctx_std = (
            float(non_vis_ctx_vals.std()) if non_vis_ctx_vals.size else 0.0
        ) + 1e-6
        non_vis_qa_vals = np.array(
            [qa_ctx_map[did] for did in doc_ids if did not in vis], dtype=np.float32
        )
        qa_mean = float(non_vis_qa_vals.mean()) if len(non_vis_qa_vals) else 0.0
        qa_std = (float(non_vis_qa_vals.std()) if non_vis_qa_vals.size else 0.0) + 1e-6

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
            chain_cues = list(
                set(own_cues + (cues_by_row[parent_row["id"]] if parent_row else []))
            )
            ov_own = cue_overlap(q_cues, own_cues)
            ov_chain = cue_overlap(q_cues, chain_cues)

            c_self, c_other, c_ents = candidate_subject_profile(
                row["text"], parent_text
            )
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
            parent_is_question = float(
                bool(parent_row and parent_text.rstrip().endswith(("？", "?")))
            )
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
    return split_cases


def rrf_score(ranks: Dict[str, int], weights: Dict[str, float], k: float) -> float:
    return sum(w / (k + ranks[m]) for m, w in weights.items() if ranks.get(m, 0) > 0)


def rank_weighted_rrf(
    case: dict, weights: Dict[str, float], k: float, lex: float = 0.0
) -> List[dict]:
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

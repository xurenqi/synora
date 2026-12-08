"""Stage R3: Lightweight Semantic Intent Recognition (7 Memory Meta-Intents + Neutral Control).

Evaluates non-keyword generalization and adversarial keyword-trap robustness across
strictly topic- and time-disjoint splits:
  - Train: Topic Group A (Tech/Office/Travel), Days 1-15 (210 samples)
  - Dev:   Topic Group B (Health/Home/Pets),   Days 16-30 (146 samples)
  - Test:  Topic Group C (Sports/Music/Finance/Cars), Days 31-45 (246 samples:
           112 standard, 112 zero-keyword, 22 adversarial keyword-trap)

Compares:
  1. Rule_Keyword (fixed keyword/regex baseline)
  2. CharNGram_LR (lightweight char 1-3-gram TF-IDF + Logistic Regression)
  3. CharNGram_LinearSVM (char TF-IDF + Calibrated LinearSVC)
  4. MA_Features_Only (existing verbatim MA A/G/P + 8h activity + dialogue features only)
  5. BGE_Prototype (frozen BGE-small-zh-v1.5 nearest class centroid)
  6. BGE_LR (frozen BGE-small-zh-v1.5 + Logistic Regression)
  7. BGE_MLP (frozen BGE-small-zh-v1.5 + 1-hidden-layer MLP)
  8. CharNGram_Plus_MA (lightweight zero-neural TF-IDF + MA features)
  9. BGE_Plus_MA_NoPrevAI (ablation: BGE + history MA features without prev-turn overlap)
 10. BGE_Plus_MA (BGE + history MA + 8h activity + prev-turn overlap)
 11. Combined_Char_BGE_MA (CharNGram + BGE + MA combined model)
 12. Cascade_Fast_To_BGE (2-stage cascade: CharNGram+MA fast path -> BGE+MA fallback)

Reproduce from repository root:
    python3 experiments/ma/context_feedback/r1_r4/run_r3.py
"""
from __future__ import annotations

import json
import math
import re
import resource
import sys
import time
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import numpy as np
from scipy.sparse import csr_matrix, hstack
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.svm import LinearSVC

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

from common.embedder import BGESmallZhEmbedder, call_ma_bridge, get_runtime_env
from r3_data import CANONICAL_KEYWORDS, INTENT_LABELS, build_r3_dataset

OUT_DIR = SCRIPT_DIR / "outputs"
OUT_DIR.mkdir(parents=True, exist_ok=True)

SHORT_HALF_LIFE_HOURS = 8.0


def cue_overlap(a: Sequence[str], b: Sequence[str]) -> float:
    if not a or not b:
        return 0.0
    bset = set(b)
    return sum(1 for x in a if x in bset) / len(a)


def predict_rule_keyword(text: str) -> Tuple[int, float]:
    """Fixed keyword baseline following priority order (self-correction before direct-correction)."""
    priority = [
        "user_self_correction",
        "prior_statement_check",
        "accuse_omission",
        "immediate_anaphora",
        "uncertain_tentative",
        "user_recall_claim",
        "direct_correction",
    ]
    for lb in priority:
        for kw in CANONICAL_KEYWORDS[lb]:
            if kw in text:
                return INTENT_LABELS.index(lb), 1.0
    return INTENT_LABELS.index("normal_query"), 0.5


def extract_ma_and_bge_features(ds: dict, embedder: BGESmallZhEmbedder) -> Dict[str, dict]:
    """Extract verbatim MA signals (A/G/P/B), 8h activity, prev-AI overlap, and BGE embeddings."""
    out = {}
    for split in ("train", "dev", "test"):
        rows = ds["histories"][split]
        recs = ds["splits"][split]
        by_id = {r["id"]: r for r in rows}

        t_ma = time.perf_counter()
        ma_res = call_ma_bridge(
            {
                "op": "ma_signals_batch",
                "rows": rows,
                "queries": [{"qid": r["qid"], "q": r["text"], "day": r["day"], "visible": []} for r in recs],
                "halfLifeDays": 30,
                "topK": 10,
            }
        )
        ma_ms = (time.perf_counter() - t_ma) * 1000.0
        cues_by_row = ma_res["cuesByRow"]
        ma_by_qid = {x["qid"]: x for x in ma_res["results"]}

        # Also extract cues for unique prev_ai texts
        uniq_prev = sorted({r["prev_ai"] for r in recs})
        prev_cues_res = call_ma_bridge({"op": "ma_cues_batch", "texts": uniq_prev})
        prev_cues_map = dict(zip(uniq_prev, prev_cues_res["cues"]))

        # Encode texts, histories, and prev_ai via BGE-small-zh-v1.5
        t_bge = time.perf_counter()
        q_embs = embedder.encode([r["text"] for r in recs], is_query=False)
        q_ret_embs = embedder.encode([r["text"] for r in recs], is_query=True)
        hist_embs = embedder.encode([r["text"] for r in rows], is_query=False)
        prev_embs = embedder.encode(uniq_prev, is_query=False)
        bge_ms = (time.perf_counter() - t_bge) * 1000.0
        prev_emb_map = dict(zip(uniq_prev, prev_embs))

        sim_hist = q_ret_embs @ hist_embs.T

        ma_feats_full = []
        ma_feats_no_prev = []
        bge_ctx_feats = []

        for idx, rec in enumerate(recs):
            txt = rec["text"]
            day = rec["day"]
            ma_q = ma_by_qid[rec["qid"]]
            q_cues = ma_q["cues"]

            pools = ma_q["pools"]
            a1 = pools["A"][0]["score"] if pools["A"] else 0.0
            a2 = pools["A"][1]["score"] if len(pools["A"]) > 1 else 0.0
            a_sum = sum(x["score"] for x in pools["A"][:5])
            g1 = pools["G"][0]["score"] if pools["G"] else 0.0
            g_sum = sum(x["score"] for x in pools["G"][:5])
            p1 = pools["P"][0]["score"] if pools["P"] else 0.0
            b1 = pools["B"][0]["score"] if pools["B"] else 0.0

            # Top-1 MA_A candidate recency (8-hour half-life)
            if pools["A"]:
                top_row = by_id[pools["A"][0]["id"]]
                top_age_h = max(0.0, (day - top_row["day"]) * 24.0)
            else:
                top_age_h = 240.0
            top_a_short_8h = 2.0 ** (-top_age_h / SHORT_HALF_LIFE_HOURS)

            # Max cue overlap with all history vs recent (<4h) history
            hist_max_ov = max((cue_overlap(q_cues, cues_by_row[r["id"]]) for r in rows), default=0.0)
            recent_rows = [r for r in rows if (day - r["day"]) * 24.0 <= 4.0]
            recent_max_ov = max((cue_overlap(q_cues, cues_by_row[r["id"]]) for r in recent_rows), default=0.0)
            old_rows = [r for r in rows if (day - r["day"]) * 24.0 > 24.0]
            old_max_ov = max((cue_overlap(q_cues, cues_by_row[r["id"]]) for r in old_rows), default=0.0)

            # Previous AI turn lexical overlap
            prev_ov = cue_overlap(q_cues, prev_cues_map[rec["prev_ai"]])

            # Basic surface dialogue-structure stats (non-keyword)
            ulen = len(txt) / 40.0
            has_q = float("？" in txt or "?" in txt)
            has_ex = float("！" in txt or "!" in txt)
            has_1p = float("我" in txt)
            has_2p = float("你" in txt)
            has_neg = float(bool(re.search(r"(不|没|别|非|绝|反|错|岔|漏|忘|瞎|胡|糊涂|乌龙|收回|撤回)", txt)))

            base_ma = [
                a1,
                a1 - a2,
                a_sum,
                g1,
                g_sum,
                p1,
                b1 / 10.0,
                len(q_cues) / 32.0,
                hist_max_ov,
                recent_max_ov,
                old_max_ov,
                recent_max_ov - old_max_ov,
                math.log1p(top_age_h) / 6.0,
                top_a_short_8h,
                ulen,
                has_q,
                has_ex,
                has_1p,
                has_2p,
                has_neg,
            ]
            ma_feats_no_prev.append(base_ma)
            ma_feats_full.append(base_ma + [prev_ov])

            # BGE contextual features (history max sim, recent vs old sim, prev-AI sim)
            hs = sim_hist[idx]
            h_max = float(hs.max()) if len(hs) else 0.0
            rec_idx = [i for i, r in enumerate(rows) if (day - r["day"]) * 24.0 <= 4.0]
            old_idx = [i for i, r in enumerate(rows) if (day - r["day"]) * 24.0 > 24.0]
            rec_bge = float(hs[rec_idx].max()) if rec_idx else 0.0
            old_bge = float(hs[old_idx].max()) if old_idx else 0.0
            prev_bge = float(q_embs[idx] @ prev_emb_map[rec["prev_ai"]])
            bge_ctx_feats.append([h_max, rec_bge, old_bge, rec_bge - old_bge, prev_bge])

        out[split] = {
            "records": recs,
            "texts": [r["text"] for r in recs],
            "y": np.array([r["label_id"] for r in recs], dtype=np.int64),
            "subsets": [r["subset"] for r in recs],
            "bge_embs": q_embs,
            "ma_no_prev": np.asarray(ma_feats_no_prev, dtype=np.float64),
            "ma_full": np.asarray(ma_feats_full, dtype=np.float64),
            "bge_ctx": np.asarray(bge_ctx_feats, dtype=np.float64),
            "timing_ms": {"ma": round(ma_ms, 2), "bge": round(bge_ms, 2)},
        }
    return out


def eval_predictions(
    recs: List[dict],
    y_true: np.ndarray,
    y_pred: np.ndarray,
    probs: np.ndarray | None = None,
    latency_ms_per_q: float | None = None,
) -> Tuple[dict, List[dict]]:
    acc = float(accuracy_score(y_true, y_pred))
    macro_f1 = float(f1_score(y_true, y_pred, average="macro", zero_division=0))
    weighted_f1 = float(f1_score(y_true, y_pred, average="weighted", zero_division=0))
    per_class_f1 = f1_score(
        y_true, y_pred, labels=list(range(len(INTENT_LABELS))), average=None, zero_division=0
    )

    # False trigger rate on normal_query (predicting non-normal when true is normal_query)
    norm_idx = INTENT_LABELS.index("normal_query")
    norm_mask = y_true == norm_idx
    ftr_normal = float(np.mean(y_pred[norm_mask] != norm_idx)) if np.any(norm_mask) else 0.0

    # Stratified evaluation by subset (standard / no_keyword / keyword_trap)
    by_subset = {}
    for sub in ("standard", "no_keyword", "keyword_trap"):
        idx = [i for i, r in enumerate(recs) if r["subset"] == sub]
        if not idx:
            continue
        yt_s = y_true[idx]
        yp_s = y_pred[idx]
        present_labels = sorted(set(yt_s.tolist()))
        by_subset[sub] = {
            "n": len(idx),
            "accuracy": round(float(accuracy_score(yt_s, yp_s)), 4),
            "macro_f1": round(
                float(f1_score(yt_s, yp_s, labels=present_labels, average="macro", zero_division=0)),
                4,
            ),
        }

    cm = confusion_matrix(y_true, y_pred, labels=list(range(len(INTENT_LABELS)))).tolist()
    per_sample = []
    for i, rec in enumerate(recs):
        conf = float(probs[i, y_pred[i]]) if probs is not None else 1.0
        per_sample.append(
            {
                "qid": rec["qid"],
                "subset": rec["subset"],
                "text": rec["text"],
                "true_label": rec["label"],
                "pred_label": INTENT_LABELS[int(y_pred[i])],
                "correct": bool(int(y_pred[i]) == int(y_true[i])),
                "confidence": round(conf, 4),
            }
        )

    summary = {
        "n": len(y_true),
        "accuracy": round(acc, 4),
        "macro_f1": round(macro_f1, 4),
        "weighted_f1": round(weighted_f1, 4),
        "normal_false_trigger_rate": round(ftr_normal, 4),
        "by_subset": by_subset,
        "per_class_f1": {
            INTENT_LABELS[i]: round(float(per_class_f1[i]), 4) for i in range(len(INTENT_LABELS))
        },
        "confusion_matrix": cm,
        "latency_ms_per_query": round(latency_ms_per_q, 4) if latency_ms_per_q is not None else None,
    }
    return summary, per_sample


def main():
    t0 = time.perf_counter()
    ds = build_r3_dataset()
    embedder = BGESmallZhEmbedder()
    feats = extract_ma_and_bge_features(ds, embedder)

    tr, dv, te = feats["train"], feats["dev"], feats["test"]
    y_tr, y_dv, y_te = tr["y"], dv["y"], te["y"]

    # Shared character n-gram TF-IDF fitted STRICTLY on Train
    vec = TfidfVectorizer(analyzer="char", ngram_range=(1, 3), min_df=2, sublinear_tf=True, max_features=6000)
    X_tr_char = vec.fit_transform(tr["texts"])
    X_dv_char = vec.transform(dv["texts"])
    X_te_char = vec.transform(te["texts"])

    # Standard scalers fitted STRICTLY on Train
    sc_ma_full = StandardScaler().fit(tr["ma_full"])
    X_tr_ma = sc_ma_full.transform(tr["ma_full"])
    X_dv_ma = sc_ma_full.transform(dv["ma_full"])
    X_te_ma = sc_ma_full.transform(te["ma_full"])

    sc_ma_noprev = StandardScaler().fit(tr["ma_no_prev"])
    X_tr_ma_np = sc_ma_noprev.transform(tr["ma_no_prev"])
    X_dv_ma_np = sc_ma_noprev.transform(dv["ma_no_prev"])
    X_te_ma_np = sc_ma_noprev.transform(te["ma_no_prev"])

    sc_bge_ctx = StandardScaler().fit(tr["bge_ctx"])
    X_tr_bctx = sc_bge_ctx.transform(tr["bge_ctx"])
    X_dv_bctx = sc_bge_ctx.transform(dv["bge_ctx"])
    X_te_bctx = sc_bge_ctx.transform(te["bge_ctx"])

    # Feature matrices for each model
    X_tr_char_ma = hstack([X_tr_char, csr_matrix(X_tr_ma * 0.35)]).tocsr()
    X_dv_char_ma = hstack([X_dv_char, csr_matrix(X_dv_ma * 0.35)]).tocsr()
    X_te_char_ma = hstack([X_te_char, csr_matrix(X_te_ma * 0.35)]).tocsr()

    X_tr_bge_ma_np = np.hstack([tr["bge_embs"], X_tr_ma_np * 0.25, X_tr_bctx[:, :4] * 0.25])
    X_dv_bge_ma_np = np.hstack([dv["bge_embs"], X_dv_ma_np * 0.25, X_dv_bctx[:, :4] * 0.25])
    X_te_bge_ma_np = np.hstack([te["bge_embs"], X_te_ma_np * 0.25, X_te_bctx[:, :4] * 0.25])

    X_tr_bge_ma = np.hstack([tr["bge_embs"], X_tr_ma * 0.25, X_tr_bctx * 0.25])
    X_dv_bge_ma = np.hstack([dv["bge_embs"], X_dv_ma * 0.25, X_dv_bctx * 0.25])
    X_te_bge_ma = np.hstack([te["bge_embs"], X_te_ma * 0.25, X_te_bctx * 0.25])

    X_tr_all = hstack([X_tr_char, csr_matrix(tr["bge_embs"] * 2.0), csr_matrix(X_tr_ma * 0.30), csr_matrix(X_tr_bctx * 0.30)]).tocsr()
    X_dv_all = hstack([X_dv_char, csr_matrix(dv["bge_embs"] * 2.0), csr_matrix(X_dv_ma * 0.30), csr_matrix(X_dv_bctx * 0.30)]).tocsr()
    X_te_all = hstack([X_te_char, csr_matrix(te["bge_embs"] * 2.0), csr_matrix(X_te_ma * 0.30), csr_matrix(X_te_bctx * 0.30)]).tocsr()

    tuned_params = {}
    results_summary: Dict[str, Dict[str, dict]] = {"train": {}, "dev": {}, "test": {}}
    results_raw_test: Dict[str, List[dict]] = {}

    def record(name: str, preds_tr, probs_tr, preds_dv, probs_dv, preds_te, probs_te, lat_ms: float):
        results_summary["train"][name], _ = eval_predictions(tr["records"], y_tr, preds_tr, probs_tr)
        results_summary["dev"][name], _ = eval_predictions(dv["records"], y_dv, preds_dv, probs_dv)
        results_summary["test"][name], raw_te = eval_predictions(te["records"], y_te, preds_te, probs_te, latency_ms_per_q=lat_ms)
        results_raw_test[name] = raw_te

    # 1. Rule_Keyword
    t1 = time.perf_counter()
    te_rule = [predict_rule_keyword(s)[0] for s in te["texts"]]
    lat_rule = (time.perf_counter() - t1) * 1000.0 / len(te["texts"])
    record(
        "Rule_Keyword",
        np.array([predict_rule_keyword(s)[0] for s in tr["texts"]]), None,
        np.array([predict_rule_keyword(s)[0] for s in dv["texts"]]), None,
        np.array(te_rule), None,
        lat_rule,
    )

    def fit_select_lr(name, Xtr, Xdv, Xte, base_lat_ms=0.0, Cs=(0.1, 0.3, 1.0, 3.0, 10.0, 30.0)):
        best = None
        for C in Cs:
            clf = LogisticRegression(C=C, max_iter=2000, random_state=42)
            clf.fit(Xtr, y_tr)
            p_dv = clf.predict(X_dv := Xdv)
            f1_dv = f1_score(y_dv, p_dv, average="macro", zero_division=0)
            if best is None or f1_dv > best[0]:
                best = (f1_dv, C, clf)
        _, best_C, clf = best
        tuned_params[name] = {"C": best_C, "dev_macro_f1": round(float(best[0]), 4)}
        t_inf = time.perf_counter()
        p_te = clf.predict(Xte)
        pr_te = clf.predict_proba(Xte)
        head_ms = (time.perf_counter() - t_inf) * 1000.0 / len(y_te)
        record(
            name,
            clf.predict(Xtr), clf.predict_proba(Xtr),
            clf.predict(Xdv), clf.predict_proba(Xdv),
            p_te, pr_te,
            base_lat_ms + head_ms,
        )
        return clf

    bge_ms_per_q = embedder.total_encode_ms / max(1, embedder.total_encoded)
    ma_ms_per_q = te["timing_ms"]["ma"] / len(y_te)

    # 2. CharNGram_LR
    clf_char = fit_select_lr("CharNGram_LR", X_tr_char, X_dv_char, X_te_char, base_lat_ms=0.15)

    # 3. CharNGram_LinearSVM
    best_svm = None
    for C in (0.1, 0.3, 1.0, 3.0, 10.0):
        base_svc = LinearSVC(C=C, random_state=42, max_iter=3000)
        cal_svc = CalibratedClassifierCV(base_svc, cv=3)
        cal_svc.fit(X_tr_char, y_tr)
        f1_dv = f1_score(y_dv, cal_svc.predict(X_dv_char), average="macro", zero_division=0)
        if best_svm is None or f1_dv > best_svm[0]:
            best_svm = (f1_dv, C, cal_svc)
    tuned_params["CharNGram_LinearSVM"] = {"C": best_svm[1], "dev_macro_f1": round(float(best_svm[0]), 4)}
    t_inf = time.perf_counter()
    p_te = best_svm[2].predict(X_te_char)
    pr_te = best_svm[2].predict_proba(X_te_char)
    lat_svm = 0.15 + (time.perf_counter() - t_inf) * 1000.0 / len(y_te)
    record("CharNGram_LinearSVM", best_svm[2].predict(X_tr_char), best_svm[2].predict_proba(X_tr_char), best_svm[2].predict(X_dv_char), best_svm[2].predict_proba(X_dv_char), p_te, pr_te, lat_svm)

    # 4. MA_Features_Only
    fit_select_lr("MA_Features_Only", X_tr_ma, X_dv_ma, X_te_ma, base_lat_ms=ma_ms_per_q)

    # 5. BGE_Prototype (class centroids from Train, temperature/normal margin tuned on Dev)
    centroids = np.zeros((len(INTENT_LABELS), tr["bge_embs"].shape[1]), dtype=np.float32)
    for c_idx in range(len(INTENT_LABELS)):
        m = tr["bge_embs"][y_tr == c_idx].mean(axis=0)
        centroids[c_idx] = m / max(1e-12, float(np.linalg.norm(m)))

    def proto_pred(E, norm_bias):
        sims = E @ centroids.T
        sims[:, 0] += norm_bias
        ex = np.exp((sims - sims.max(axis=1, keepdims=True)) * 12.0)
        pr = ex / ex.sum(axis=1, keepdims=True)
        return sims.argmax(axis=1), pr

    best_nb = max(
        np.linspace(-0.08, 0.12, 21),
        key=lambda nb: f1_score(y_dv, proto_pred(dv["bge_embs"], float(nb))[0], average="macro", zero_division=0),
    )
    tuned_params["BGE_Prototype"] = {"normal_bias": round(float(best_nb), 4)}
    t_inf = time.perf_counter()
    p_te, pr_te = proto_pred(te["bge_embs"], float(best_nb))
    lat_proto = bge_ms_per_q + (time.perf_counter() - t_inf) * 1000.0 / len(y_te)
    p_tr, pr_tr = proto_pred(tr["bge_embs"], float(best_nb))
    p_dv, pr_dv = proto_pred(dv["bge_embs"], float(best_nb))
    record("BGE_Prototype", p_tr, pr_tr, p_dv, pr_dv, p_te, pr_te, lat_proto)

    # 6. BGE_LR
    fit_select_lr("BGE_LR", tr["bge_embs"], dv["bge_embs"], te["bge_embs"], base_lat_ms=bge_ms_per_q)

    # 7. BGE_MLP (lightweight 1-hidden-layer MLP)
    best_mlp = None
    for alpha in (1e-3, 1e-2, 5e-2, 0.2):
        for hdim in (32, 64):
            mlp = MLPClassifier(hidden_layer_sizes=(hdim,), alpha=alpha, max_iter=600, random_state=42)
            mlp.fit(tr["bge_embs"], y_tr)
            f1_dv = f1_score(y_dv, mlp.predict(dv["bge_embs"]), average="macro", zero_division=0)
            if best_mlp is None or f1_dv > best_mlp[0]:
                best_mlp = (f1_dv, hdim, alpha, mlp)
    tuned_params["BGE_MLP"] = {"hidden_dim": best_mlp[1], "alpha": best_mlp[2], "dev_macro_f1": round(float(best_mlp[0]), 4)}
    t_inf = time.perf_counter()
    p_te = best_mlp[3].predict(te["bge_embs"])
    pr_te = best_mlp[3].predict_proba(te["bge_embs"])
    lat_mlp = bge_ms_per_q + (time.perf_counter() - t_inf) * 1000.0 / len(y_te)
    record("BGE_MLP", best_mlp[3].predict(tr["bge_embs"]), best_mlp[3].predict_proba(tr["bge_embs"]), best_mlp[3].predict(dv["bge_embs"]), best_mlp[3].predict_proba(dv["bge_embs"]), p_te, pr_te, lat_mlp)

    # 8. CharNGram_Plus_MA (ultra-lightweight zero-neural)
    clf_char_ma = fit_select_lr("CharNGram_Plus_MA", X_tr_char_ma, X_dv_char_ma, X_te_char_ma, base_lat_ms=0.15 + ma_ms_per_q)

    # 9. BGE_Plus_MA_NoPrevAI (ablation without prev-AI overlap)
    fit_select_lr("BGE_Plus_MA_NoPrevAI", X_tr_bge_ma_np, X_dv_bge_ma_np, X_te_bge_ma_np, base_lat_ms=bge_ms_per_q + ma_ms_per_q)

    # 10. BGE_Plus_MA
    clf_bge_ma = fit_select_lr("BGE_Plus_MA", X_tr_bge_ma, X_dv_bge_ma, X_te_bge_ma, base_lat_ms=bge_ms_per_q + ma_ms_per_q)

    # 11. Combined_Char_BGE_MA
    clf_all = fit_select_lr("Combined_Char_BGE_MA", X_tr_all, X_dv_all, X_te_all, base_lat_ms=0.15 + bge_ms_per_q + ma_ms_per_q)

    # 12. Cascade_Fast_To_BGE: Stage-1 CharNGram_Plus_MA -> invoke Combined_Char_BGE_MA only if max_prob < tau
    pr_dv_fast = clf_char_ma.predict_proba(X_dv_char_ma)
    pr_dv_full = clf_all.predict_proba(X_dv_all)
    best_cas = None
    for tau in np.linspace(0.45, 0.90, 19):
        use_full = pr_dv_fast.max(axis=1) < tau
        pr_mix = np.where(use_full[:, None], pr_dv_full, pr_dv_fast)
        f1_dv = f1_score(y_dv, pr_mix.argmax(axis=1), average="macro", zero_division=0)
        bge_rate = float(use_full.mean())
        score = f1_dv - 0.03 * bge_rate
        if best_cas is None or score > best_cas[0]:
            best_cas = (score, float(tau), f1_dv, bge_rate)
    _, cas_tau, _, dv_bge_rate = best_cas

    def run_cascade(X_fast, X_full):
        pf = clf_char_ma.predict_proba(X_fast)
        pl = clf_all.predict_proba(X_full)
        use_full = pf.max(axis=1) < cas_tau
        pm = np.where(use_full[:, None], pl, pf)
        return pm.argmax(axis=1), pm, float(use_full.mean())

    p_tr, pr_tr, _ = run_cascade(X_tr_char_ma, X_tr_all)
    p_dv, pr_dv, _ = run_cascade(X_dv_char_ma, X_dv_all)
    p_te, pr_te, te_bge_rate = run_cascade(X_te_char_ma, X_te_all)
    tuned_params["Cascade_Fast_To_BGE"] = {
        "fast_conf_threshold": round(cas_tau, 4),
        "dev_bge_invocation_rate": round(dv_bge_rate, 4),
        "test_bge_invocation_rate": round(te_bge_rate, 4),
    }
    lat_cas = 0.15 + ma_ms_per_q + te_bge_rate * bge_ms_per_q
    record("Cascade_Fast_To_BGE", p_tr, pr_tr, p_dv, pr_dv, p_te, pr_te, lat_cas)

    # 13. Low-Dim Probability Stacking (prevents 512-d topic-heavy BGE from drowning char stance)
    from sklearn.model_selection import StratifiedKFold
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    oof_char = np.zeros((len(y_tr), len(INTENT_LABELS)), dtype=np.float64)
    oof_bge = np.zeros((len(y_tr), len(INTENT_LABELS)), dtype=np.float64)
    c_char_best = tuned_params["CharNGram_LR"]["C"]
    c_bge_best = tuned_params["BGE_LR"]["C"]
    for tr_i, va_i in skf.split(X_tr_char, y_tr):
        m1 = LogisticRegression(C=c_char_best, max_iter=2000, random_state=42).fit(X_tr_char[tr_i], y_tr[tr_i])
        oof_char[va_i] = m1.predict_proba(X_tr_char[va_i])
        m2 = LogisticRegression(C=c_bge_best, max_iter=2000, random_state=42).fit(tr["bge_embs"][tr_i], y_tr[tr_i])
        oof_bge[va_i] = m2.predict_proba(tr["bge_embs"][va_i])
    clf_bge_only = LogisticRegression(C=c_bge_best, max_iter=2000, random_state=42).fit(tr["bge_embs"], y_tr)

    # Grounding subset of MA features: [a1, a_sum, g1, p1, hist_max_ov, recent_max_ov, old_max_ov, top_a_short_8h, prev_ov]
    g_idx = [0, 2, 3, 5, 8, 9, 10, 13, 20]
    X_tr_stack = np.hstack([oof_char, oof_bge, X_tr_ma[:, g_idx] * 0.4, X_tr_bctx * 0.5])
    X_dv_stack = np.hstack([clf_char.predict_proba(X_dv_char), clf_bge_only.predict_proba(dv["bge_embs"]), X_dv_ma[:, g_idx] * 0.4, X_dv_bctx * 0.5])
    X_te_stack = np.hstack([clf_char.predict_proba(X_te_char), clf_bge_only.predict_proba(te["bge_embs"]), X_te_ma[:, g_idx] * 0.4, X_te_bctx * 0.5])
    fit_select_lr("Stacked_Prob_Meta", X_tr_stack, X_dv_stack, X_te_stack, base_lat_ms=0.15 + bge_ms_per_q + ma_ms_per_q)

    # 14 & 15. 2-Factor Architecture: Discourse Stance x Memory-Grounding Gate!
    # Separates "what discourse stance is expressed" from "is this grounded in user memory/prev turn vs daily chitchat".
    # Binary target for grounding gate: y_grounded = 1 iff true label != normal_query OR utterance is grounded in memory
    # Wait: even cleaner & strictly label-based: P(is_meta_intent_grounded | grounding_features, stance_max_prob)
    y_tr_meta = (y_tr != 0).astype(np.int64)
    y_dv_meta = (y_dv != 0).astype(np.int64)

    # 14. Zero-neural 2-Factor: CharNGram_LinearSVM stance + MA-only grounding gate
    # Features for zero-neural grounding gate: MA grounding + max non-normal stance prob from CharSVM
    oof_svm = np.zeros((len(y_tr), len(INTENT_LABELS)), dtype=np.float64)
    c_svm_best = tuned_params["CharNGram_LinearSVM"]["C"]
    for tr_i, va_i in skf.split(X_tr_char, y_tr):
        ms = CalibratedClassifierCV(LinearSVC(C=c_svm_best, random_state=42, max_iter=3000), cv=3).fit(X_tr_char[tr_i], y_tr[tr_i])
        oof_svm[va_i] = ms.predict_proba(X_tr_char[va_i])
    pr_dv_svm = best_svm[2].predict_proba(X_dv_char)
    pr_te_svm = best_svm[2].predict_proba(X_te_char)

    def make_gate_feats(pr_stance, ma_mat, bctx_mat=None):
        p_norm = pr_stance[:, 0:1]
        p_meta_max = pr_stance[:, 1:].max(axis=1, keepdims=True)
        # Raw unscaled MA grounding indicators: hist_max_ov, recent_max_ov, prev_ov, a1
        g_raw = ma_mat[:, [0, 8, 9, 13, 20]]
        parts = [p_norm, p_meta_max, g_raw]
        if bctx_mat is not None:
            parts.append(bctx_mat[:, [0, 1, 4]])  # h_max_bge, rec_bge, prev_ai_bge
        return np.hstack(parts)

    G_tr_ma = make_gate_feats(oof_svm, tr["ma_full"], None)
    G_dv_ma = make_gate_feats(pr_dv_svm, dv["ma_full"], None)
    G_te_ma = make_gate_feats(pr_te_svm, te["ma_full"], None)
    sc_gma = StandardScaler().fit(G_tr_ma)

    best_gma = None
    for C in (0.1, 0.5, 1.0, 3.0):
        gclf = LogisticRegression(C=C, max_iter=1000, random_state=42).fit(sc_gma.transform(G_tr_ma), y_tr_meta)
        pg_dv = gclf.predict_proba(sc_gma.transform(G_dv_ma))[:, 1]
        for thr in np.linspace(0.25, 0.75, 21):
            pred_dv = np.where(pg_dv >= thr, 1 + pr_dv_svm[:, 1:].argmax(axis=1), 0)
            f1_dv = f1_score(y_dv, pred_dv, average="macro", zero_division=0)
            if best_gma is None or f1_dv > best_gma[0]:
                best_gma = (f1_dv, C, float(thr), gclf)
    _, gma_C, gma_thr, gma_clf = best_gma
    tuned_params["Gated_Char_x_MA_ZeroBGE"] = {"C": gma_C, "gate_threshold": round(gma_thr, 4), "dev_macro_f1": round(float(best_gma[0]), 4)}

    def apply_2factor(pr_stance, G_mat, sc_g, g_clf, thr):
        pg = g_clf.predict_proba(sc_g.transform(G_mat))[:, 1]
        preds = np.where(pg >= thr, 1 + pr_stance[:, 1:].argmax(axis=1), 0)
        probs = pr_stance.copy()
        probs[:, 0] = 1.0 - pg
        meta_sum = np.clip(probs[:, 1:].sum(axis=1, keepdims=True), 1e-9, None)
        probs[:, 1:] = probs[:, 1:] / meta_sum * pg[:, None]
        return preds, probs

    p_tr, pr_tr = apply_2factor(oof_svm, G_tr_ma, sc_gma, gma_clf, gma_thr)
    p_dv, pr_dv = apply_2factor(pr_dv_svm, G_dv_ma, sc_gma, gma_clf, gma_thr)
    p_te, pr_te = apply_2factor(pr_te_svm, G_te_ma, sc_gma, gma_clf, gma_thr)
    record("Gated_Char_x_MA_ZeroBGE", p_tr, pr_tr, p_dv, pr_dv, p_te, pr_te, 0.20 + ma_ms_per_q)

    # 15. Full 2-Factor: Blended Discourse Stance (CharSVM + BGE_LR) x (MA + BGE-Context Grounding Gate)
    best_alpha = max(
        np.linspace(0.0, 0.5, 11),
        key=lambda a: f1_score(y_dv, ((1 - a) * pr_dv_svm + a * clf_bge_only.predict_proba(dv["bge_embs"])).argmax(axis=1), average="macro", zero_division=0),
    )
    pr_tr_blend = (1.0 - best_alpha) * oof_svm + best_alpha * oof_bge
    pr_dv_blend = (1.0 - best_alpha) * pr_dv_svm + best_alpha * clf_bge_only.predict_proba(dv["bge_embs"])
    pr_te_blend = (1.0 - best_alpha) * pr_te_svm + best_alpha * clf_bge_only.predict_proba(te["bge_embs"])

    G_tr_full = make_gate_feats(pr_tr_blend, tr["ma_full"], tr["bge_ctx"])
    G_dv_full = make_gate_feats(pr_dv_blend, dv["ma_full"], dv["bge_ctx"])
    G_te_full = make_gate_feats(pr_te_blend, te["ma_full"], te["bge_ctx"])
    sc_gfull = StandardScaler().fit(G_tr_full)

    best_gfull = None
    for C in (0.1, 0.5, 1.0, 3.0):
        gclf = LogisticRegression(C=C, max_iter=1000, random_state=42).fit(sc_gfull.transform(G_tr_full), y_tr_meta)
        pg_dv = gclf.predict_proba(sc_gfull.transform(G_dv_full))[:, 1]
        for thr in np.linspace(0.25, 0.75, 21):
            pred_dv = np.where(pg_dv >= thr, 1 + pr_dv_blend[:, 1:].argmax(axis=1), 0)
            f1_dv = f1_score(y_dv, pred_dv, average="macro", zero_division=0)
            if best_gfull is None or f1_dv > best_gfull[0]:
                best_gfull = (f1_dv, C, float(thr), gclf)
    _, gf_C, gf_thr, gf_clf = best_gfull
    tuned_params["Gated_Stance_x_Grounding"] = {
        "bge_stance_blend": round(float(best_alpha), 4),
        "C": gf_C,
        "gate_threshold": round(gf_thr, 4),
        "dev_macro_f1": round(float(best_gfull[0]), 4),
    }
    p_tr, pr_tr = apply_2factor(pr_tr_blend, G_tr_full, sc_gfull, gf_clf, gf_thr)
    p_dv, pr_dv = apply_2factor(pr_dv_blend, G_dv_full, sc_gfull, gf_clf, gf_thr)
    p_te, pr_te = apply_2factor(pr_te_blend, G_te_full, sc_gfull, gf_clf, gf_thr)
    # Note: In production pipeline, BGE query embedding is ALREADY computed in R1 retrieval -> ~0.3ms incremental head!
    record("Gated_Stance_x_Grounding", p_tr, pr_tr, p_dv, pr_dv, p_te, pr_te, 0.25 + ma_ms_per_q + bge_ms_per_q)

    wall_s = round(time.perf_counter() - t0, 2)
    summary_payload = {
        "stage": "R3",
        "labels": INTENT_LABELS,
        "dataset_meta": ds["meta"],
        "runtime_env": get_runtime_env(embedder.onnx_path),
        "timing": {
            "total_wall_seconds": wall_s,
            "bge_unique_texts_encoded": embedder.total_encoded,
            "bge_ms_per_text": round(bge_ms_per_q, 2),
            "ma_ms_per_query_test": round(ma_ms_per_q, 2),
        },
        "hyperparams_tuned_on_dev": tuned_params,
        "metrics": results_summary,
    }

    with (OUT_DIR / "r3_summary.json").open("w", encoding="utf-8") as f:
        json.dump(summary_payload, f, ensure_ascii=False, indent=2)
    with (OUT_DIR / "r3_results_raw.json").open("w", encoding="utf-8") as f:
        json.dump(
            {
                "stage": "R3",
                "labels": INTENT_LABELS,
                "hyperparams_tuned_on_dev": tuned_params,
                "test_per_sample": results_raw_test,
            },
            f,
            ensure_ascii=False,
            indent=2,
        )

    print("=== R3 FROZEN TEST RESULTS (246 samples: 112 std / 112 no_kw / 22 kw_trap, unseen topics Days 31-45) ===")
    hdr = f"{'Model':25s} | {'Acc':6s} | {'MacF1':6s} | {'StdF1':6s} | {'NoKwF1':6s} | {'TrapAc':6s} | {'NormFTR':7s} | {'ms/q':6s}"
    print(hdr)
    print("-" * len(hdr))
    for mname, s in results_summary["test"].items():
        bs = s["by_subset"]
        print(
            f"{mname:25s} | {s['accuracy']:.4f} | {s['macro_f1']:.4f} | "
            f"{bs['standard']['macro_f1']:.4f} | {bs['no_keyword']['macro_f1']:.4f} | "
            f"{bs['keyword_trap']['accuracy']:.4f} | {s['normal_false_trigger_rate']:.4f}  | "
            f"{s['latency_ms_per_query']:6.2f}"
        )

    print("\n=== PER-CLASS F1 ON FROZEN TEST (key models) ===")
    show = [
        "Rule_Keyword", "CharNGram_LinearSVM", "MA_Features_Only", "BGE_LR",
        "BGE_Plus_MA", "Combined_Char_BGE_MA", "Stacked_Prob_Meta",
        "Gated_Char_x_MA_ZeroBGE", "Gated_Stance_x_Grounding",
    ]
    print(f"{'Class':22s} | " + " | ".join(f"{m[:9]:9s}" for m in show))
    for lb in INTENT_LABELS:
        vals = [f"{results_summary['test'][m]['per_class_f1'][lb]:9.3f}" for m in show]
        print(f"{lb:22s} | " + " | ".join(vals))

    print("\nTuned 2-Factor params:", json.dumps({k: tuned_params[k] for k in ("Stacked_Prob_Meta", "Gated_Char_x_MA_ZeroBGE", "Gated_Stance_x_Grounding")}, ensure_ascii=False))
    print(f"Wall time: {wall_s}s | Peak RSS MB: {round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2)}")


if __name__ == "__main__":
    main()

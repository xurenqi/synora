"""
Synora MA Minimal Associative Diffusion Sandbox - Core Algorithms (v2)
Key updates:
  1. Strict separation of Semantic Similarity (e.g., BGE cosine / synonymy) from
     Associative Co-occurrence (graph edges). Never infer redundancy merely from
     sharing episodic memory neighbors or associative co-occurrence!
  2. Added B0_Sparse control: identical per-step soft-threshold theta & competition beta
     as M2, with resonance gamma=0, isolating efficiency (truncation) vs resonance gain.
"""

from __future__ import annotations

import math
import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple


@dataclass
class RunMetrics:
    scores: Dict[str, float]
    elapsed_ms: float
    steps: int
    avg_active_nodes: float
    max_active_nodes: int
    edge_traversals: int
    extinguished: bool
    peak_total_energy: float
    final_total_energy: float
    resonance_events: int = 0
    node_sources: Dict[str, List[float]] = field(default_factory=dict)


class NormalizedMemoryGraph:
    """
    Sparse weighted associative graph with:
      - Symmetric degree normalization (suppressing high-degree hubs)
      - Separate semantic similarity table (modeling BGE cosine similarity)
        strictly decoupled from associative graph edges.
    """

    def __init__(self, eps_deg: float = 1.0):
        self.eps_deg = eps_deg
        self.raw_adj: Dict[str, Dict[str, float]] = defaultdict(dict)
        self.node_types: Dict[str, str] = {}  # "concept" or "memory"
        self.norm_adj: Dict[str, List[Tuple[str, float]]] = {}
        self.norm_adj_map: Dict[str, Dict[str, float]] = {}
        self.deg: Dict[str, float] = {}
        self.memory_nodes: Set[str] = set()
        # Separate semantic similarity (e.g., BGE cosine) between concepts,
        # distinct from associative co-occurrence edges.
        self.semantic_sim: Dict[Tuple[str, str], float] = {}
        self._built = False

    def add_node(self, node_id: str, node_type: str = "concept") -> None:
        self.node_types[node_id] = node_type
        if node_type == "memory":
            self.memory_nodes.add(node_id)
        if node_id not in self.raw_adj:
            self.raw_adj[node_id] = {}
        self._built = False

    def add_edge(self, u: str, v: str, weight: float = 1.0, undirected: bool = True) -> None:
        if u == v or weight <= 0.0:
            return
        if u not in self.node_types:
            self.node_types[u] = "concept"
        if v not in self.node_types:
            self.node_types[v] = "concept"
        self.raw_adj[u][v] = self.raw_adj[u].get(v, 0.0) + weight
        if undirected:
            self.raw_adj[v][u] = self.raw_adj[v].get(u, 0.0) + weight
        self._built = False

    def set_semantic_similarity(self, u: str, v: str, sim: float) -> None:
        """Record external semantic similarity (e.g., BGE cosine), separate from associative links."""
        if u == v:
            return
        key = (u, v) if u < v else (v, u)
        self.semantic_sim[key] = max(0.0, min(1.0, sim))

    def get_semantic_similarity(self, u: str, v: str) -> float:
        if u == v:
            return 1.0
        key = (u, v) if u < v else (v, u)
        return self.semantic_sim.get(key, 0.0)

    def build(self) -> None:
        self.deg = {u: sum(nbrs.values()) for u, nbrs in self.raw_adj.items()}
        self.norm_adj = {}
        self.norm_adj_map = {}

        for u, nbrs in self.raw_adj.items():
            du = math.sqrt(self.deg[u] + self.eps_deg)
            lst: List[Tuple[str, float]] = []
            mp: Dict[str, float] = {}
            for v, w in nbrs.items():
                dv = math.sqrt(self.deg.get(v, 0.0) + self.eps_deg)
                nw = w / (du * dv)
                lst.append((v, nw))
                mp[v] = nw
            lst.sort(key=lambda x: x[1], reverse=True)
            self.norm_adj[u] = lst
            self.norm_adj_map[u] = mp
        self._built = True

    def ensure_built(self) -> None:
        if not self._built:
            self.build()

    def compute_gram_and_init(
        self,
        seeds: Sequence[Tuple[str, float]],
        use_gram: bool = True,
        tau_syn: float = 0.78,
    ) -> Tuple[List[str], List[float], List[List[float]], List[List[float]]]:
        """
        Compute semantic independence Gram matrix G using ONLY true semantic similarity
        (e.g., BGE cosine >= tau_syn), NEVER conflating associative graph co-occurrence
        or shared memory neighbors with synonymy/redundancy.

        For sim >= tau_syn, smoothly maps [tau_syn, 1.0] -> [0, 1.0] or retains sim
        above threshold so near-synonyms (0.85~0.95) are penalized while associative
        pairs (0.45~0.68) remain completely orthogonal (G_uv = 0).
        """
        self.ensure_built()
        merged: Dict[str, float] = {}
        for s_id, w in seeds:
            if s_id in self.norm_adj_map and w > 0.0:
                merged[s_id] = max(merged.get(s_id, 0.0), w)

        seed_ids = list(merged.keys())
        k = len(seed_ids)
        if k == 0:
            return [], [], [], []

        G = [[0.0] * k for _ in range(k)]
        for i in range(k):
            G[i][i] = 1.0
            if not use_gram:
                continue
            u = seed_ids[i]
            for j in range(i + 1, k):
                v = seed_ids[j]
                raw_sim = self.get_semantic_similarity(u, v)
                # Strict synonymy threshold: associative pairs (< tau_syn) stay 0!
                sim = raw_sim if raw_sim >= tau_syn else 0.0
                G[i][j] = sim
                G[j][i] = sim

        D = [[max(0.0, 1.0 - G[i][j]) for j in range(k)] for i in range(k)]

        init_weights: List[float] = []
        for i, s_id in enumerate(seed_ids):
            w_raw = merged[s_id]
            if use_gram:
                eff_mult = sum(G[i][j] * G[i][j] for j in range(k))
                init_weights.append(w_raw / max(1.0, eff_mult))
            else:
                init_weights.append(w_raw)

        return seed_ids, init_weights, G, D


def compute_synergy_R(vec: List[float], D: List[List[float]]) -> float:
    """Compute R(s) = sqrt(s^T D s) for non-negative s and symmetric D = 11^T - G."""
    k = len(vec)
    if k <= 1:
        return 0.0
    quad = 0.0
    for u in range(k):
        su = vec[u]
        if su <= 0.0:
            continue
        du = D[u]
        for v in range(u + 1, k):
            sv = vec[v]
            if sv > 0.0:
                quad += 2.0 * du[v] * su * sv
    return math.sqrt(quad) if quad > 0.0 else 0.0


def run_b0_linear(
    graph: NormalizedMemoryGraph,
    seeds: Sequence[Tuple[str, float]],
    delta: float = 0.50,
    eta: float = 0.38,
    t_max: int = 12,
    use_gram: bool = True,
    tau_syn: float = 0.78,
    target_nodes: Optional[Set[str]] = None,
    eps_prune: float = 1e-6,
) -> RunMetrics:
    """B0_Linear: Pure linear multi-source diffusion (gamma=0, beta=0, theta=0)."""
    t0 = time.perf_counter()
    seed_ids, init_w, _, _ = graph.compute_gram_and_init(seeds, use_gram=use_gram, tau_syn=tau_syn)
    k = len(seed_ids)
    if k == 0:
        return RunMetrics({}, 0.0, 0, 0.0, 0, 0, True, 0.0, 0.0)

    seed_set = set(seed_ids)
    act: Dict[str, float] = {seed_ids[i]: init_w[i] for i in range(k)}
    cum_scores: Dict[str, float] = defaultdict(float)

    edge_trav = 0
    active_counts: List[int] = []
    peak_e = sum(act.values())
    stay = 1.0 - delta
    steps_run = 0

    for _ in range(t_max):
        steps_run += 1
        nxt: Dict[str, float] = defaultdict(float)
        for u, val in act.items():
            if val <= eps_prune:
                continue
            nxt[u] += stay * val
            nbrs = graph.norm_adj[u]
            edge_trav += len(nbrs)
            eta_val = eta * val
            for v, nw in nbrs:
                nxt[v] += eta_val * nw

        act = {u: v for u, v in nxt.items() if v > eps_prune}
        active_counts.append(len(act))
        tot_e = sum(act.values())
        if tot_e > peak_e:
            peak_e = tot_e
        for u, v in act.items():
            if u not in seed_set and (target_nodes is None or u in target_nodes):
                cum_scores[u] += v
        if not act:
            break

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    final_e = sum(act.values())
    return RunMetrics(
        scores=dict(cum_scores),
        elapsed_ms=elapsed_ms,
        steps=steps_run,
        avg_active_nodes=sum(active_counts) / max(1, len(active_counts)),
        max_active_nodes=max(active_counts, default=0),
        edge_traversals=edge_trav,
        extinguished=(final_e <= eps_prune),
        peak_total_energy=peak_e,
        final_total_energy=final_e,
    )


def run_b0_sparse(
    graph: NormalizedMemoryGraph,
    seeds: Sequence[Tuple[str, float]],
    delta: float = 0.50,
    eta: float = 0.38,
    beta: float = 0.03,
    theta: float = 0.001,
    t_max: int = 12,
    use_gram: bool = True,
    tau_syn: float = 0.78,
    target_nodes: Optional[Set[str]] = None,
) -> RunMetrics:
    """
    B0_Sparse: Exact linear control with IDENTICAL per-step soft-threshold (theta)
    and divisive competition (beta) as M2, but resonance disabled (gamma=0).
    Uses scalar activation (exact for linear propagation) so CPU comparison is fair!
    """
    t0 = time.perf_counter()
    seed_ids, init_w, _, _ = graph.compute_gram_and_init(seeds, use_gram=use_gram, tau_syn=tau_syn)
    k = len(seed_ids)
    if k == 0:
        return RunMetrics({}, 0.0, 0, 0.0, 0, 0, True, 0.0, 0.0)

    seed_set = set(seed_ids)
    state: Dict[str, float] = {seed_ids[i]: init_w[i] for i in range(k)}
    cum_scores: Dict[str, float] = defaultdict(float)

    edge_trav = 0
    active_counts: List[int] = []
    peak_e = sum(init_w)
    stay = 1.0 - delta
    steps_run = 0

    for _ in range(t_max):
        if not state:
            break
        steps_run += 1

        y_map: Dict[str, float] = defaultdict(float)
        for u, val in state.items():
            if val <= 0.0:
                continue
            y_map[u] += stay * val
            nbrs = graph.norm_adj[u]
            edge_trav += len(nbrs)
            eta_val = eta * val
            for v, nw in nbrs:
                y_map[v] += eta_val * nw

        tot_y = sum(y_map.values())
        denom = 1.0 + beta * tot_y

        next_state: Dict[str, float] = {}
        tot_next = 0.0
        for u, val in y_map.items():
            norm_val = val / denom
            if norm_val > theta:
                new_val = norm_val - theta
                next_state[u] = new_val
                tot_next += new_val
                if u not in seed_set and (target_nodes is None or u in target_nodes):
                    cum_scores[u] += new_val

        state = next_state
        active_counts.append(len(state))
        if tot_next > peak_e:
            peak_e = tot_next
        if not state:
            break

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    final_e = sum(state.values())
    return RunMetrics(
        scores=dict(cum_scores),
        elapsed_ms=elapsed_ms,
        steps=steps_run,
        avg_active_nodes=sum(active_counts) / max(1, len(active_counts)),
        max_active_nodes=max(active_counts, default=0),
        edge_traversals=edge_trav,
        extinguished=(len(state) == 0),
        peak_total_energy=peak_e,
        final_total_energy=final_e,
    )


def run_b1_decoupled_push(
    graph: NormalizedMemoryGraph,
    seeds: Sequence[Tuple[str, float]],
    delta: float = 0.50,
    eta: float = 0.38,
    gamma_post: float = 2.0,
    beta_post: float = 0.03,
    theta_post: float = 0.004,
    push_eps: float = 1e-4,
    use_gram: bool = True,
    tau_syn: float = 0.78,
    target_nodes: Optional[Set[str]] = None,
) -> RunMetrics:
    """B1 (Plan 1 Baseline): Decoupled Local Forward Push PPR + post-hoc Gram synergy."""
    t0 = time.perf_counter()
    seed_ids, init_w, _, D = graph.compute_gram_and_init(seeds, use_gram=use_gram, tau_syn=tau_syn)
    k = len(seed_ids)
    if k == 0:
        return RunMetrics({}, 0.0, 0, 0.0, 0, 0, True, 0.0, 0.0)

    seed_set = set(seed_ids)
    alpha = max(0.05, min(0.95, 1.0 - eta / delta))
    edge_trav = 0
    total_pushes = 0
    node_vecs: Dict[str, List[float]] = {}

    for src_idx in range(k):
        s_node = seed_ids[src_idx]
        w0 = init_w[src_idx]
        p: Dict[str, float] = defaultdict(float)
        r: Dict[str, float] = {s_node: w0}
        q = deque([s_node])
        in_q = {s_node}

        while q:
            u = q.popleft()
            in_q.discard(u)
            ru = r.get(u, 0.0)
            if ru <= push_eps:
                continue
            p[u] += alpha * ru
            push_mass = (1.0 - alpha) * ru
            r[u] = 0.0
            nbrs = graph.norm_adj[u]
            edge_trav += len(nbrs)
            total_pushes += 1
            for v, nw in nbrs:
                delta_r = push_mass * nw
                if delta_r > 0.0:
                    nv = r.get(v, 0.0) + delta_r
                    r[v] = nv
                    if nv > push_eps and v not in in_q:
                        q.append(v)
                        in_q.add(v)

        for u, val in p.items():
            if u in seed_set:
                continue
            if target_nodes is not None and u not in target_nodes:
                continue
            vec = node_vecs.get(u)
            if vec is None:
                vec = [0.0] * k
                node_vecs[u] = vec
            vec[src_idx] = val / delta

    raw_scores: Dict[str, float] = {}
    res_events = 0
    for u, vec in node_vecs.items():
        l1 = sum(vec)
        r_val = compute_synergy_R(vec, D)
        if r_val > 1e-6:
            res_events += 1
        raw_scores[u] = l1 + gamma_post * r_val

    tot_raw = sum(raw_scores.values())
    denom = 1.0 + beta_post * tot_raw
    final_scores: Dict[str, float] = {}
    for u, sc in raw_scores.items():
        norm_sc = sc / denom
        shrunk = norm_sc - theta_post
        if shrunk > 0.0:
            final_scores[u] = shrunk

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    final_e = sum(final_scores.values())
    return RunMetrics(
        scores=final_scores,
        elapsed_ms=elapsed_ms,
        steps=total_pushes,
        avg_active_nodes=float(len(node_vecs)),
        max_active_nodes=len(node_vecs),
        edge_traversals=edge_trav,
        extinguished=(len(final_scores) == 0),
        peak_total_energy=tot_raw,
        final_total_energy=final_e,
        resonance_events=res_events,
        node_sources=node_vecs,
    )


def run_m2_coupled(
    graph: NormalizedMemoryGraph,
    seeds: Sequence[Tuple[str, float]],
    delta: float = 0.50,
    eta: float = 0.38,
    gamma: float = 0.55,
    beta: float = 0.03,
    theta: float = 0.001,
    t_max: int = 12,
    use_gram: bool = True,
    tau_syn: float = 0.78,
    target_nodes: Optional[Set[str]] = None,
    theta_r_mult: float = 2.0,
) -> RunMetrics:
    """
    M2 (Plan 2 Core): Minimal online coupled multi-source diffusion.
    Reuses existing MA graph + external semantic similarity (BGE) for synonymy Gram G.
    """
    t0 = time.perf_counter()
    seed_ids, init_w, _, D = graph.compute_gram_and_init(seeds, use_gram=use_gram, tau_syn=tau_syn)
    k = len(seed_ids)
    if k == 0:
        return RunMetrics({}, 0.0, 0, 0.0, 0, 0, True, 0.0, 0.0)

    seed_set = set(seed_ids)
    theta_r = max(1e-6, theta_r_mult * theta)
    stay = 1.0 - delta

    state: Dict[str, List[float]] = {}
    for i in range(k):
        vec = [0.0] * k
        vec[i] = init_w[i]
        state[seed_ids[i]] = vec

    cum_scores: Dict[str, float] = defaultdict(float)
    cum_sources: Dict[str, List[float]] = {}

    edge_trav = 0
    active_counts: List[int] = []
    peak_e = sum(init_w)
    steps_run = 0
    res_events = 0

    for _ in range(t_max):
        if not state:
            break
        steps_run += 1

        y_map: Dict[str, List[float]] = {}
        for u, s_vec in state.items():
            a_u = sum(s_vec)
            if a_u <= 0.0:
                continue

            r_u = compute_synergy_R(s_vec, D)
            boost_scale = stay
            if gamma > 0.0 and r_u > 0.0:
                psi_r = (r_u * r_u) / (theta_r + r_u)
                boost_scale += gamma * (psi_r / a_u)
                res_events += 1

            yu = y_map.get(u)
            if yu is None:
                y_map[u] = [boost_scale * x for x in s_vec]
            else:
                for idx in range(k):
                    yu[idx] += boost_scale * s_vec[idx]

            nbrs = graph.norm_adj[u]
            edge_trav += len(nbrs)
            for v, nw in nbrs:
                coeff = eta * nw
                yv = y_map.get(v)
                if yv is None:
                    y_map[v] = [coeff * x for x in s_vec]
                else:
                    for idx in range(k):
                        yv[idx] += coeff * s_vec[idx]

        y_l1: Dict[str, float] = {u: sum(vec) for u, vec in y_map.items()}
        tot_y = sum(y_l1.values())
        denom = 1.0 + beta * tot_y

        next_state: Dict[str, List[float]] = {}
        tot_next = 0.0
        for u, vec in y_map.items():
            norm_l1 = y_l1[u] / denom
            if norm_l1 > theta:
                scale = (1.0 - theta / norm_l1) / denom
                new_vec = [scale * x for x in vec]
                new_l1 = norm_l1 - theta
                next_state[u] = new_vec
                tot_next += new_l1

                if u not in seed_set and (target_nodes is None or u in target_nodes):
                    cum_scores[u] += new_l1
                    cs = cum_sources.get(u)
                    if cs is None:
                        cum_sources[u] = list(new_vec)
                    else:
                        for idx in range(k):
                            cs[idx] += new_vec[idx]

        state = next_state
        active_counts.append(len(state))
        if tot_next > peak_e:
            peak_e = tot_next

        if not state:
            break

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    final_e = sum(sum(v) for v in state.values())
    return RunMetrics(
        scores=dict(cum_scores),
        elapsed_ms=elapsed_ms,
        steps=steps_run,
        avg_active_nodes=sum(active_counts) / max(1, len(active_counts)),
        max_active_nodes=max(active_counts, default=0),
        edge_traversals=edge_trav,
        extinguished=(len(state) == 0),
        peak_total_energy=peak_e,
        final_total_energy=final_e,
        resonance_events=res_events,
        node_sources=cum_sources,
    )

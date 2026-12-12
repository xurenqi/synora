"""
Scale-Invariant Online Coupled Resonance with Strict Compute Budgets (v3 Research Prototype).
Standalone module in synora_ma_sandbox/; does NOT modify frozen v2 algorithms.py or production.

Key Mathematical Properties:
  1. Exact 1-Homogeneity (Scale Invariance):
     Scaling all initial seed weights by any c > 0 yields IDENTICAL active node sets,
     IDENTICAL edge traversals, IDENTICAL resonance ratios, and IDENTICAL node rankings.
  2. Quadratic Purity Resonance (Zero Absolute Threshold theta_r):
     rho_i = (s_i^T D s_i) / ||s_i||_1^2 = 1 - p_i^T G p_i in [0, 1 - 1/K_eff).
     Suppresses tiny accidental hub leakage quadratically (e.g., 99%/1% -> 0.0198)
     while rewarding balanced convergence (50%/50% -> 0.50) and preserving exact source ratios p_i.
  3. Three Independent Hard Compute Budgets:
     - max_steps (T_max): max propagation iterations
     - max_active_nodes (B_nodes): max active nodes kept per step
     - max_edge_traversals (B_edges): hard ceiling on total edge visits per query
  4. Weak-Source Protection Before Convergence:
     Splits B_nodes into:
       (a) Per-source reserved exploration slots (reserve_ratio * B_nodes / K_0), ranked by
           channel u's own signal s_{i,u} with per-source relative floor tau_rel * w_u^(0);
       (b) Shared competitive pool for remaining slots, ranked by total activation a_i.
     Edge budget is also expanded round-robin across reserved channels first so a strong/dense
     seed cannot starve a weak seed before they meet.
"""

from __future__ import annotations

import math
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Set, Tuple

from rebuild.ma_runtime.m2_v3.algorithms import NormalizedMemoryGraph


@dataclass(frozen=True)
class BudgetConfig:
    max_steps: int = 10
    max_active_nodes: int = 64
    max_edge_traversals: int = 2000
    reserve_ratio: float = 0.50   # Fraction of max_active_nodes reserved per-source
    tau_rel: float = 0.004        # Relative pruning floor against each source's own w_u^(0)
    max_fanout: Optional[int] = None  # Optional cap on neighbors visited per single node expansion


@dataclass
class ScaleInvariantMetrics:
    scores: Dict[str, float]
    elapsed_ms: float
    steps: int
    avg_active_nodes: float
    max_active_nodes: int
    edge_traversals: int
    hit_node_cap_steps: int
    hit_edge_cap: bool
    extinguished: bool
    peak_energy_ratio: float      # peak E(t) / E0 (scale-invariant)
    final_energy_ratio: float     # final E(t) / E0 (scale-invariant)
    resonance_events: int
    node_sources: Dict[str, List[float]] = field(default_factory=dict)


def compute_quad_purity(vec: List[float], a_val: float, D: List[List[float]]) -> float:
    """
    Scale-invariant quadratic purity:
      rho(s) = (s^T D s) / (||s||_1)^2 = 1 - p^T G p  in [0, 1).
    Zero extra parameters; strictly 0-homogeneous (invariant to scaling s by c > 0).
    """
    k = len(vec)
    if k <= 1 or a_val <= 0.0:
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
    return quad / (a_val * a_val) if quad > 0.0 else 0.0


def _select_frontier_with_source_protection(
    cand_map: Dict[str, List[float]],
    cand_l1: Dict[str, float],
    init_w: List[float],
    budget: BudgetConfig,
) -> Tuple[List[str], Dict[str, List[float]], bool]:
    """
    Selects up to budget.max_active_nodes surviving nodes from cand_map in a
    100% scale-invariant way while protecting weak sources before convergence.

    Returns:
      ordered_ids : expansion order (round-robin reserved per-source first, then shared pool)
      selected    : node_id -> source vector
      hit_cap     : True if eligible candidates exceeded budget.max_active_nodes
    """
    k = len(init_w)
    tau = budget.tau_rel
    b_max = budget.max_active_nodes

    # Step 1: Filter by per-source relative floor: survives iff exists u with y_{i,u} > tau * w_u^(0)
    # Strictly invariant to global scaling c*w AND protects weak seeds (evaluated vs own w_u^(0)).
    eligible: List[str] = []
    for u_node, vec in cand_map.items():
        keep = False
        for ch in range(k):
            w0 = init_w[ch]
            if w0 > 0.0 and vec[ch] > tau * w0:
                keep = True
                break
        if keep:
            eligible.append(u_node)

    if not eligible:
        return [], {}, False

    hit_cap = len(eligible) > b_max
    if len(eligible) <= b_max:
        # Still produce fair round-robin order so edge budget cannot starve weak sources!
        pass

    # Step 2: Per-source reserved exploration slots
    reserve_total = int(math.floor(b_max * budget.reserve_ratio)) if k > 1 and budget.reserve_ratio > 0.0 else 0
    per_src_quota = max(1, reserve_total // k) if reserve_total > 0 else 0

    per_src_lists: List[List[str]] = [[] for _ in range(k)]
    selected_set: Set[str] = set()

    if per_src_quota > 0:
        for ch in range(k):
            w0 = init_w[ch]
            if w0 <= 0.0:
                continue
            floor_ch = tau * w0
            # Rank nodes strictly by channel ch's own mass (tie-break by node id for determinism)
            ch_cands = [
                (cand_map[nid][ch], nid)
                for nid in eligible
                if cand_map[nid][ch] > floor_ch
            ]
            ch_cands.sort(key=lambda x: (-x[0], x[1]))
            picked = 0
            for _, nid in ch_cands:
                if picked >= per_src_quota:
                    break
                per_src_lists[ch].append(nid)
                selected_set.add(nid)
                picked += 1

    # Round-robin interleave reserved nodes across sources (deduplicated)
    ordered_ids: List[str] = []
    seen_order: Set[str] = set()
    if per_src_quota > 0:
        for slot in range(per_src_quota):
            for ch in range(k):
                if slot < len(per_src_lists[ch]):
                    nid = per_src_lists[ch][slot]
                    if nid not in seen_order:
                        seen_order.add(nid)
                        ordered_ids.append(nid)

    # Step 3: Shared competitive pool fills remaining slots up to b_max by total activation a_i
    rem_slots = b_max - len(ordered_ids)
    if rem_slots > 0:
        shared_cands = [
            (cand_l1[nid], nid)
            for nid in eligible
            if nid not in seen_order
        ]
        shared_cands.sort(key=lambda x: (-x[0], x[1]))
        for _, nid in shared_cands[:rem_slots]:
            ordered_ids.append(nid)
            seen_order.add(nid)

    selected = {nid: cand_map[nid] for nid in ordered_ids}
    return ordered_ids, selected, hit_cap


def run_si_diffusion(
    graph: NormalizedMemoryGraph,
    seeds: Sequence[Tuple[str, float]],
    delta: float = 0.50,
    eta: float = 0.38,
    gamma: float = 0.90,
    beta: float = 0.05,
    budget: BudgetConfig = BudgetConfig(),
    use_gram: bool = True,
    tau_syn: float = 0.78,
    posthoc_gamma: float = 0.0,
    target_nodes: Optional[Set[str]] = None,
    # Optional cap on maximum resonance boost rho_eff = min(rho, rho_cap) to prevent 4-way hub overshoot
    rho_cap: float = 0.55,
    observer=None,
    resonance=None,
) -> ScaleInvariantMetrics:
    """
    Unified scale-invariant multi-source diffusion engine under strict compute budgets.
      - Plain Multi-Source Diffusion : gamma=0.0, posthoc_gamma=0.0
      - Post-Hoc Fusion Baseline     : gamma=0.0, posthoc_gamma>0.0
      - Scale-Invariant Online M2    : gamma>0.0, posthoc_gamma=0.0
    """
    t0 = time.perf_counter()
    seed_ids, init_w, _, D = graph.compute_gram_and_init(
        seeds, use_gram=use_gram, tau_syn=tau_syn
    )
    k = len(seed_ids)
    e0 = sum(init_w)
    if k == 0 or e0 <= 0.0:
        return ScaleInvariantMetrics({}, 0.0, 0, 0.0, 0, 0, 0, False, True, 0.0, 0.0, 0)

    seed_set = set(seed_ids)
    stay = 1.0 - delta

    # Initialize active state & round-robin order (seeds themselves)
    state: Dict[str, List[float]] = {}
    ordered_active: List[str] = []
    for i in range(k):
        vec = [0.0] * k
        vec[i] = init_w[i]
        state[seed_ids[i]] = vec
        ordered_active.append(seed_ids[i])

    cum_scores: Dict[str, float] = defaultdict(float)
    cum_sources: Dict[str, List[float]] = {}

    edge_trav = 0
    hit_node_cap_steps = 0
    hit_edge_cap = False
    active_counts: List[int] = []
    peak_ratio = 1.0
    steps_run = 0
    res_events = 0

    for step in range(budget.max_steps):
        if not ordered_active:
            break
        rem_edges_total = budget.max_edge_traversals - edge_trav
        if rem_edges_total <= 0:
            hit_edge_cap = True
            break

        steps_run += 1
        y_map: Dict[str, List[float]] = {}

        # Per-step edge pacing: reserve enough budget so later hops can still expand,
        # while allowing unused earlier budget to roll over naturally.
        rem_steps = budget.max_steps - step
        # Allow up to 2x average remaining budget per step so peak middle steps (hops 2-4)
        # aren't artificially choked, while total is strictly bounded by max_edge_traversals.
        step_edge_limit = min(rem_edges_total, max(1, (2 * rem_edges_total + rem_steps - 1) // rem_steps))
        step_edges_used = 0

        if observer is not None:
            observer.begin(stay)
        for u in ordered_active:
            s_vec = state[u]
            a_u = sum(s_vec)
            if a_u <= 0.0:
                continue

            # 1. Self-retention (linear decay)
            yu = y_map.get(u)
            if yu is None:
                y_map[u] = [stay * x for x in s_vec]
            else:
                for idx in range(k):
                    yu[idx] += stay * s_vec[idx]

            # 2. Budgeted outward propagation (ordered_active is already source-fair round-robin)
            if step_edges_used >= step_edge_limit:
                continue
            nbrs = graph.norm_adj[u]
            limit_u = len(nbrs)
            if budget.max_fanout is not None and budget.max_fanout < limit_u:
                limit_u = budget.max_fanout
            avail = step_edge_limit - step_edges_used
            if avail < limit_u:
                limit_u = avail
                if edge_trav + step_edges_used + limit_u >= budget.max_edge_traversals:
                    hit_edge_cap = True

            for e_idx in range(limit_u):
                v, nw = nbrs[e_idx]
                coeff = eta * nw
                if observer is not None:
                    observer.edge(u, v, coeff, s_vec)
                yv = y_map.get(v)
                if yv is None:
                    y_map[v] = [coeff * x for x in s_vec]
                else:
                    for idx in range(k):
                        yv[idx] += coeff * s_vec[idx]

            step_edges_used += limit_u

        edge_trav += step_edges_used
        if edge_trav >= budget.max_edge_traversals:
            hit_edge_cap = True

        # 3. Immediate scale-invariant online resonance upon arrival (BEFORE Top-B pruning!)
        #    y_i <- (1 + gamma * min(rho(y_i), rho_cap)) * y_i
        #    Strictly 1-homogeneous & preserves exact source vector proportions p_i.
        y_l1: Dict[str, float] = {}
        for u, vec in y_map.items():
            a_val = sum(vec)
            if a_val <= 0.0:
                continue
            if gamma > 0.0:
                rho_u = compute_quad_purity(vec, a_val, D)
                if resonance is not None:
                    rho_u = resonance(u, vec, a_val, D, rho_u)
                if rho_u > 0.0:
                    eff_rho = rho_u if rho_u <= rho_cap else rho_cap
                    mult = 1.0 + gamma * eff_rho
                    for idx in range(k):
                        vec[idx] *= mult
                    a_val *= mult
                    res_events += 1
            y_l1[u] = a_val

        # 4. Scale-invariant global divisive damping: denom = 1 + beta * (E_y / E_0)
        tot_y = sum(y_l1.values())
        denom = 1.0 + beta * (tot_y / e0)

        cand_map: Dict[str, List[float]] = {}
        cand_l1: Dict[str, float] = {}
        inv_denom = 1.0 / denom
        for u, a_val in y_l1.items():
            vec = y_map[u]
            cand_map[u] = [inv_denom * x for x in vec]
            cand_l1[u] = a_val * inv_denom

        # 4. Weak-source-protected frontier selection (strictly bounded by max_active_nodes)
        ordered_active, state, hit_cap = _select_frontier_with_source_protection(
            cand_map, cand_l1, init_w, budget
        )
        if hit_cap:
            hit_node_cap_steps += 1

        active_counts.append(len(state))
        tot_next = sum(cand_l1[u] for u in ordered_active)
        ratio = tot_next / e0
        if ratio > peak_ratio:
            peak_ratio = ratio

        if observer is not None:
            observer.finish(state, seed_set)

        # 5. Time-integral readout accumulation
        for u in ordered_active:
            if u not in seed_set and (target_nodes is None or u in target_nodes):
                val = cand_l1[u]
                cum_scores[u] += val
                vec = state[u]
                cs = cum_sources.get(u)
                if cs is None:
                    cum_sources[u] = list(vec)
                else:
                    for idx in range(k):
                        cs[idx] += vec[idx]

        if not ordered_active:
            break

    # Optional post-hoc scale-invariant synergy fusion (for Plan-1 style budgeted control)
    final_scores: Dict[str, float]
    if posthoc_gamma > 0.0:
        final_scores = {}
        for u, sc in cum_scores.items():
            vec = cum_sources.get(u)
            if vec is not None and sc > 0.0:
                rho = compute_quad_purity(vec, sc, D)
                eff_rho = rho if rho <= rho_cap else rho_cap
                final_scores[u] = sc * (1.0 + posthoc_gamma * eff_rho)
            else:
                final_scores[u] = sc
    else:
        final_scores = dict(cum_scores)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    final_e = sum(sum(v) for v in state.values())
    return ScaleInvariantMetrics(
        scores=final_scores,
        elapsed_ms=elapsed_ms,
        steps=steps_run,
        avg_active_nodes=sum(active_counts) / max(1, len(active_counts)),
        max_active_nodes=max(active_counts, default=0),
        edge_traversals=edge_trav,
        hit_node_cap_steps=hit_node_cap_steps,
        hit_edge_cap=hit_edge_cap,
        extinguished=(len(state) == 0),
        peak_energy_ratio=peak_ratio,
        final_energy_ratio=final_e / e0,
        resonance_events=res_events,
        node_sources=cum_sources,
    )

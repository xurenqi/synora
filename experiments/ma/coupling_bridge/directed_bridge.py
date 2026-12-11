"""Adapt Synora's effective MA_P edges and weighted candidate families to M2.
Run with the original sandbox on PYTHONPATH. No I/O or production changes.
"""
import math
from algorithms import NormalizedMemoryGraph, run_m2_coupled


class DirectedMA(NormalizedMemoryGraph):
    """Preserve effective edges including self-loops, never normalize twice."""
    def __init__(self, packet, families=None, similarities=None):
        super().__init__()
        if packet['schema'] != 1:
            raise ValueError('unknown packet schema')
        self.families = families or {}
        for row in packet['nodes']:
            node = row['node']
            if node in self.node_types:
                raise ValueError('duplicate node')
            self.add_node(node)
        for edge in packet['edges']:
            u, v, w = edge['source'], edge['target'], edge['weight']
            if u not in self.node_types or v not in self.node_types or not math.isfinite(w) or w <= 0:
                raise ValueError('invalid edge')
            if v in self.raw_adj[u]:
                raise ValueError('duplicate edge')
            self.raw_adj[u][v] = w
        for (u, v), sim in (similarities or {}).items():
            if not math.isfinite(sim) or not -1 <= sim <= 1:
                raise ValueError('invalid similarity')
            self.set_semantic_similarity(u, v, sim)
        self.build()

    def build(self):
        self.deg = {u: sum(edges.values()) for u, edges in self.raw_adj.items()}
        if any(d > .7 + 1e-10 for d in self.deg.values()):
            raise ValueError('not effective MA_P weights')
        self.norm_adj_map = {u: dict(edges) for u, edges in self.raw_adj.items()}
        self.norm_adj = {u: sorted(edges.items(), key=lambda p: (-p[1], p[0])) for u, edges in self.raw_adj.items()}
        self._built = True

    def compute_gram_and_init(self, seeds, use_gram=True, tau_syn=.78):
        ids, weights, G, D = super().compute_gram_and_init(seeds, use_gram=False, tau_syn=tau_syn)
        families = [self.families.get(u, ('node', u)) for u in ids]
        for i, u in enumerate(ids):
            # Family suppression is independent of the optional semantic Gram.
            # Do not penalize initial weights again within pre-budgeted families.
            redundancy = {}
            for j, v in enumerate(ids):
                if i == j:
                    continue
                if families[i] == families[j]:
                    D[i][j] = 0.
                    continue
                sim = self.get_semantic_similarity(u, v) if use_gram else 0.
                sim = sim if sim >= tau_syn else 0.
                G[i][j], D[i][j] = sim, 1. - sim
                redundancy[families[j]] = max(redundancy.get(families[j], 0.), sim * sim)
            # Cap semantic redundancy at one contribution per other family.
            weights[i] /= 1. + sum(redundancy.values())
        return ids, weights, G, D


def prepare(packet, candidates=None, budget='sum1', *, candidate_weights='raw'):
    """Select known nodes; merge duplicate values by max and union their families.
    Candidate weights are already specificity-adjusted. No second IDF pass.
    Current lexical export supplies raw weights: cap each family at its maximum
    known member before global scaling. Older pre-budgeted inputs must explicitly
    use candidate_weights='budgeted' to avoid applying the cap twice.
    """
    known = {n['node'] for n in packet['nodes']}
    items = packet['seeds'] if candidates is None else candidates
    if candidate_weights not in ('raw', 'budgeted'):
        raise ValueError('unknown candidate weight contract')
    parent, values, unknown = {}, {}, set()
    def root(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            x = parent[x]
        return x
    for item in items:
        # Typed label IDs must not be flattened to their display value.
        node = item['node'] if 'node' in item else item['value']
        w = item['weight']
        if not math.isfinite(w) or w < 0:
            raise ValueError('invalid seed weight')
        if not w:
            continue
        group = ('node', node) if candidates is None else ('family', item['family'])
        nr, gr = root(('node', node)), root(group)
        parent[nr] = gr
        if node not in known:
            unknown.add(node)
            continue
        values[node] = max(values.get(node, 0.), w)
    families = {node: root(('node', node)) for node in values}
    if candidates is not None and candidate_weights == 'raw':
        groups = {}
        for node, family in families.items():
            groups.setdefault(family, []).append(node)
        for members in groups.values():
            total = sum(values[n] for n in members)
            cap = max(values[n] for n in members)
            if total > cap:
                for n in members:
                    values[n] *= cap / total
    if budget not in ('sum1', 'family_count', 'raw'):
        raise ValueError('unknown seed budget')
    total = sum(values.values())
    target = 1. if budget == 'sum1' else len(set(families.values())) if budget == 'family_count' else total
    seeds = list(values.items()) if budget == "raw" else [(u, w * target / total) for u, w in values.items()] if total else []
    return seeds, families, sorted(unknown)


def project(packet, mass):
    idf = {n['node']: n['idf'] for n in packet['nodes']}
    rows = [(r['ref'], sum(mass.get(w, 0.) * idf[w] for w in r['terms']) / math.sqrt(max(1, len(r['terms'])))) for r in packet['candidates']]
    return sorted(((r,s) for r,s in rows if s > 0), key=lambda x: (-x[1], x[0]))


def run(packet, candidates=None, budget='sum1', similarities=None, *, candidate_weights='raw', **params):
    seeds, families, unknown = prepare(packet, candidates, budget, candidate_weights=candidate_weights)
    graph = DirectedMA(packet, families, similarities)
    result = run_m2_coupled(graph, seeds, **params)
    # Original M2 excludes the seed nodes from its accumulated output;
    # this is a supplemental channel, not a replacement of direct recall.
    return project(packet, result.scores), result, unknown

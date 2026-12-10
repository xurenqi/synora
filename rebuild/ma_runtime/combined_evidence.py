"""Combined candidate policy. No certified facts, no primary route mutation."""
from . import evidence_policy

MODES=("shadow","review")

def select(query, ranked, rows, legacy, graph, *, literal=False,
           conflict="unknown", limit=3):
    slot=evidence_policy.evaluate(query,ranked,rows,legacy,literal=literal,
                                 conflict=conflict,limit=limit)
    old=tuple(c["ref"] for c in legacy)
    if slot["state"]=="protected_evidence":
        return dict(slot,state="protected_evidence")
    if slot["slots"]:
        return slot
    # A complete unconflicted candidate path may only use live, eligible
    # original-source refs in the current ranking. Never fill arbitrary slots.
    # Identity and factual truth are NOT certified by the graph.
    if graph and graph.get("state") in ("candidate_path","candidate_only"):
        refs=tuple(graph.get("_refs",()))
        eligible={c["id"] for c in ranked}
        scoped={r["id"]:r["text"] for r in rows}
        valid={c["id"] for c in ranked if c["id"] in scoped
               and scoped[c["id"]]==c["text"] and c["id"].endswith(":user")
               and not c.get("cand_is_question") and not c.get("is_ack")
               and not c.get("subj_mismatch")}
        if refs and len(refs)<=limit and len(set(refs))==len(refs) and set(refs)<=eligible&valid:
            return dict(slot,refs=refs,state="graph_candidate")
    return dict(slot,refs=old,state="legacy")

def public_graph(graph):
    return {k:v for k,v in graph.items() if k!="_refs"}

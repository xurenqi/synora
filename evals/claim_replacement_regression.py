"""Offline acceptance of V5's new contract using actual earlier fixture outputs.

The reviewed mapping is an explicit test artifact, never a production
fallback, automatic repair, or new model result. Original raw outputs
and their rejected statuses remain unchanged.
"""
from copy import deepcopy
from pathlib import Path
from evals.cognition_review import read_json,fingerprint
from evals.claim_scope_pilot import plan
from synora.claim_proposal_v5 import preview
from synora.claim_proposal_v4 import preview as v4_preview
from evals.cognition_pilot import _claims
from synora.store import Conflict,encode

def review_d01(root):
    root=Path(root)
    case=plan()["cases"][0]
    original=read_json(root/"result.json")
    if original["status"]!="completed" or len(original["rows"])!=6:
        raise ValueError("completed original run required")
    selected={r["arm"]:r for r in original["rows"] if r["id"]=="D01"}
    if set(selected)!={"claims_v2","claims_v4"}:raise ValueError("original D01 pair required")
    v2=selected["claims_v2"];v4=selected["claims_v4"]
    if any(r["status"]!="invalid_proposal" or r["applied"] is not False for r in selected.values()):
        raise ValueError("expected original rejected previews")
    # Verify original exact failure modes instead of repairing arbitrary data.
    import json
    from synora.claim_proposal import _unique
    p2=json.loads(v2["raw"]["text"],object_pairs_hook=_unique)
    p4=json.loads(v4["raw"]["text"],object_pairs_hook=_unique)
    ops=p2["edits"];groups=p4["decisions"]
    if (len(ops)!=2 or ops[0]["op"]!="add" or ops[1]!={"op":"close","record":"s1","at":case["at"]}
        or len(groups)!=3 or groups[0]["scope"]!="durable"
        or groups[0]["edits"]!=[ops[1],ops[0]]
        or groups[1:]!=[{"scope":"durable","edits":[]},{"scope":"current_turn","edits":[]}]):
        raise ValueError("original D01 failure evidence differs")
    for decoder,row in ((_claims,v2),(v4_preview,v4)):
        try:decoder(row["raw"]["text"],case,row["observation_event"])
        except (ValueError,Conflict):pass
        else:raise AssertionError("old invalid proposal unexpectedly accepted")
    # Human-reviewed translation into the NEW contract, not a generic adapter.
    mapped={"edits":[{"op":"replace","record":"s1","claim":deepcopy(ops[0]["claim"])}],
            "nonpersistent":["redundant","current_turn"]}
    status,after,decoded=preview(encode(mapped),case,v4["observation_event"])
    assert status=="preview" and len(after)==3
    assert after[0]["until"]==case["at"] and after[1]==case["claims"][1]
    assert after[2]["text"]==ops[0]["claim"]["text"]
    assert after[2]["origin"]=="unreviewed_synthetic_proposal"
    return {"scope":"manual_offline_contract_regression_not_model_result",
            "original_result_sha256":fingerprint(original),
            "original_statuses":{a:r["status"] for a,r in selected.items()},
            "mapped":mapped,"preview":after,"applied":False,
            "expanded_edit_count":len(decoded["proposal"]["edits"])}

"""Research-only orchestration boundary. No production DB or model calls.

Ranker and evidence validator are injected separately: ranking confidence
is not a certificate. ACE C is preserved until counterfactual validation.
"""
from dataclasses import dataclass
from typing import Callable

@dataclass(frozen=True)
class Evidence:
    owner: str
    ref: str
    version: str
    accepted: bool
    complete: bool
    conflict: bool
    exact_scope: bool
    visible: bool = False

@dataclass(frozen=True)
class Decision:
    route: str
    refs: tuple[str, ...]
    reason: str

def decide(owner: str, legacy: str, candidates: list[Evidence],
           validate: Callable[[Evidence], bool], *, memory_required: bool,
           snapshot_complete: bool, budget: int = 3) -> Decision:
    if legacy not in ("A", "B", "C"):
        raise ValueError("invalid route")
    if not snapshot_complete:
        return Decision(legacy, (), "incomplete_snapshot")
    if not memory_required:
        return Decision(legacy, (), "legacy_non_memory")
    if any(c.conflict for c in candidates if c.owner == owner):
        return Decision("C" if legacy == "C" else "B", (), "conflicting_evidence")
    valid = tuple(dict.fromkeys(c.ref for c in candidates
        if c.owner == owner and c.ref and c.version and c.accepted
        and c.complete and c.exact_scope and validate(c)))
    if not valid or len(valid) > budget:
        return Decision("C" if legacy == "C" else "B", (), "insufficient_evidence")
    return Decision("C" if legacy == "C" else "A", valid, "validated_evidence")

def completed_window(turns):
    """Caller supplies ordered, completed, same-session turn records."""
    return tuple(turns[-5:])

def review_due(completed_count, last_reviewed):
    """Return next full six-turn batch, not an unbounded backlog."""
    if not 0 <= last_reviewed <= completed_count or last_reviewed % 6:
        raise ValueError("invalid review cursor")
    return tuple(range(last_reviewed+1, last_reviewed+7)) if completed_count-last_reviewed >= 6 else ()

def short_activation(age_hours):
    if age_hours < 0:
        raise ValueError("future activation")
    return 2 ** (-age_hours / 8)

# Feedback weights are intentionally not chosen here: manual ratings stay
# separate; factual corrections require a verified versioned memory update.

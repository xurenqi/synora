"""Explicit context assembly, not a cognitive policy or a summarizer.

The trusted application supplies ordered prefix blocks, changing context and
completed turn pairs. No model calls, retrieval, database mutation or implicit
promotion of stored text to system instructions happen here.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable
import hashlib
import json

Message = dict[str, str]
Measure = Callable[[list[Message]], int]


def content_characters(messages: list[Message]) -> int:
    """Content characters only, not tokens or provider billing units."""
    return sum(len(m["content"]) for m in messages)


def _copy_messages(messages: Iterable[Message]) -> list[Message]:
    result = []
    for m in messages:
        if not isinstance(m, dict) or m.get("role") not in ("system", "user", "assistant") or not isinstance(m.get("content"), str):
            raise ValueError("invalid context message")
        result.append({"role": m["role"], "content": m["content"]})
    return result


@dataclass(frozen=True)
class ContextPlan:
    messages: list[Message]
    units: int
    unit_name: str
    prefix_units: int
    prefix_digest: str
    retained_turns: int
    omitted_turns: int
    history_start: int = 0


def plan_context(*, prefix: Iterable[Message] = (), context: Iterable[Message] = (),
                 recent: Iterable[tuple[str, str]] = (), tail: Iterable[Message] = (), prompt: str,
                 budget: int, measure: Measure | None = None,
                 unit_name: str | None = None, history_batch: int = 1) -> ContextPlan:
    """Keep required messages intact; fit a contiguous suffix of complete turns.

    Prefix order is preserved, so a changing suffix cannot alter its message
    digest. This is a local stability indicator, not proof of provider caching.
    Recent pairs must arrive oldest first. Tail messages are required and follow retained history. Required context is never silently
    discarded. A custom measurement must name its units; real billed token
    counts still come from the existing provider usage ledger.
    """
    if type(history_batch) is not int or history_batch < 1:
        raise ValueError("positive history batch required")
    if type(budget) is not int or budget <= 0:
        raise ValueError("positive context budget required")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("nonempty prompt required")
    if measure is None:
        if unit_name not in (None, "characters"):
            raise ValueError("default measurement counts characters")
        measure = content_characters
        unit_name = "characters"
    elif not callable(measure) or not isinstance(unit_name, str) or not unit_name.strip():
        raise ValueError("custom measurement requires named units")

    def count(messages):
        value = measure(_copy_messages(messages))
        if type(value) is not int or value < 0:
            raise ValueError("invalid context measurement")
        return value

    stable = _copy_messages(prefix)
    required = stable + _copy_messages(context)
    ending = _copy_messages(tail) + [{"role": "user", "content": prompt}]
    pairs = []
    for turn in recent:
        if not isinstance(turn, (tuple, list)) or len(turn) != 2 or not all(isinstance(x, str) for x in turn):
            raise ValueError("recent history requires complete turn pairs")
        pairs.append([{"role": "user", "content": turn[0]},
                      {"role": "assistant", "content": turn[1]}])

    messages = required + ending
    units = count(messages)
    if units > budget:
        raise ValueError("required context exceeds budget")
    suffix = []
    kept = 0
    for pair in reversed(pairs):
        candidate = required + pair + suffix + ending
        size = count(candidate)
        if size > budget:
            break
        suffix = pair + suffix
        messages, units = candidate, size
        kept += 1

    # If a character cap forces a cut, remove whole oldest batches where
    # possible; retain up to five recent turns instead of over-pruning.
    # The cap remains authoritative for oversized messages.
    if history_batch > 1 and kept < len(pairs):
        dropped = len(pairs) - kept
        rounded = ((dropped + history_batch - 1) // history_batch) * history_batch
        target = max(min(kept, 5), len(pairs) - rounded)
        if target < kept:
            kept = target
            messages = required + [m for pair in pairs[len(pairs)-kept:] for m in pair] + ending
            units = count(messages)

    digest = hashlib.sha256(json.dumps(stable, ensure_ascii=False, sort_keys=True,
                                      separators=(",", ":")).encode("utf-8")).hexdigest()
    return ContextPlan(messages, units, unit_name, count(stable), digest,
                       kept, len(pairs) - kept, len(required))

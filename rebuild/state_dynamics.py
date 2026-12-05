"""Pure, deterministic time rules for explicitly simulated numeric attributes.

Evaluation is lazy: no timers, model calls, or persisted writes are required.
A rule's server-owned anchor survives edits to unrelated properties.
"""
from __future__ import annotations

import math

MAX_NUMBER = 10**15
MAX_SECONDS = 366 * 24 * 3600


def number(v):
    return type(v) in (int, float) and abs(v) <= MAX_NUMBER and math.isfinite(v)


def validate_rule(block, key, rule):
    value = block["properties"].get(key)
    if block["source"] != "simulated" or not number(value):
        raise ValueError("time rules require a simulated numeric property")
    if block.get("frequency", {}).get(key, "fast") != "fast":
        raise ValueError("time rules require high frequency")
    if not isinstance(rule, dict):
        raise ValueError("invalid time rule")
    mode = rule.get("mode")
    param = "target" if mode == "approach" else "amplitude" if mode == "wave" else None
    if param is None or set(rule) - {"mode", "seconds", param, "since"} or not {"mode", "seconds", param} <= set(rule):
        raise ValueError("invalid time rule fields")
    if type(rule["seconds"]) is not int or not 1 <= rule["seconds"] <= MAX_SECONDS:
        raise ValueError("invalid time rule duration")
    if not number(rule[param]):
        raise ValueError("invalid time rule parameter")
    if mode == "wave" and (rule[param] < 0 or abs(value) + rule[param] > MAX_NUMBER):
        raise ValueError("wave exceeds allowed numeric range")


def _spec(rule):
    return {k:v for k,v in rule.items() if k != "since"}


def strip_anchors(blocks):
    return [{**b, **({"rules": {k:_spec(v) for k,v in b["rules"].items()}} if b.get("rules") else {})}
            for b in blocks]


def anchor(blocks, old_blocks, now):
    previous = {b["name"]: b for b in old_blocks}
    out = []
    for b in blocks:
        old = previous.get(b["name"], {})
        rules = {}
        for key, rule in b.get("rules", {}).items():
            old_rule = old.get("rules", {}).get(key)
            spec = _spec(rule)
            same = (old_rule is not None and _spec(old_rule) == spec
                    and old.get("properties", {}).get(key) == b["properties"][key]
                    and old.get("source") == b["source"])
            rules[key] = {**spec, "since": old_rule["since"] if same else now}
        out.append({**b, **({"rules": rules} if rules else {})})
    return out


def has_rules(state):
    return any(b.get("rules") for b in state["blocks"])


def evaluate(state, now):
    """Return the observed values, without the time-rule configuration."""
    blocks = []
    for block in state["blocks"]:
        b = {k:v for k,v in block.items() if k != "rules"}
        props = dict(b["properties"])
        for key, rule in block.get("rules", {}).items():
            base = props[key]
            elapsed = max(0.0, now - rule["since"])
            if rule["mode"] == "approach":
                fraction = min(1.0, elapsed / rule["seconds"])
                value = base + (rule["target"] - base) * fraction
            else:
                phase = (elapsed % rule["seconds"]) / rule["seconds"]
                value = base + rule["amplitude"] * math.sin(2 * math.pi * phase)
            props[key] = round(max(-MAX_NUMBER, min(MAX_NUMBER, value)), 6)
        b["properties"] = props
        blocks.append(b)
    return {**state, "blocks": blocks}

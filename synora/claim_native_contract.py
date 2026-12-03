"""Fixed native strict transport candidate for V5 proposals.

The wire representation uses closed objects, not arbitrary property names.
An empty end string denotes an open interval, and an empty pair list denotes
unconditional scope. This is an explicitly versioned lossless encoding, not
a repair path for malformed legacy responses. No network or tool dispatch.
"""
from __future__ import annotations
import json
from copy import deepcopy
from .claim_proposal import _unique, MAX_OUTPUT, MAX_EDITS
from .claim_proposal_v5 import PROMPT_V5, NONPERSISTENT, preview
from .claim_view import _name
from .decision_envelope import _usage
from .store import Conflict

FUNCTION_NAME="synora_claim_proposal_v1"
CONTRACT=FUNCTION_NAME+":strict"
PROMPT_NATIVE=PROMPT_V5.replace(
    "Return exactly one JSON object",
    "Return exactly one call to synora_claim_proposal_v1 with arguments"
).replace(
    "Use conditions={} when none; otherwise a JSON object with lowercase ASCII "
    "identifier string keys and values, never numbers, booleans or arrays.",
    "In this wire format conditions is a list of objects {key,value}, both "
    "lowercase ASCII identifier strings; use [] when none. No duplicate keys."
).replace("until=null allowed","until is a string: use an empty string for no end")
PROMPT_NATIVE += (
    " The required function is a data envelope only, not an executable tool. "
    "Follow its exact schema. In claim arguments use until=\"\" for an open "
    "interval, never null. No arbitrary extra properties."
)
# Candidate only: retain the exact original prompt for existing receipts.
PROMPT_NATIVE_SCOPE_V2 = PROMPT_NATIVE + (
    " One claim must express exactly one durable rule with exactly one scope. "
    "Never put a conditional exception into the text of an unconditional claim. "
    "When the same observation changes a default AND introduces an exception, "
    "use separate operations: replace the old default with only the new default "
    "(conditions=[]), then add a separate same-key/topic claim containing only "
    "the exception, with its nonempty conditions list. This also applies if "
    "both rules appear in a single sentence. For example, default color blue "
    "changed to green, but outdoor items use orange: replace default with green; "
    "add orange with conditions=[{key:environment,value:outdoor}]. "
    "Do not combine green and orange in either claim. Keep independent unchanged "
    "rules unchanged. Before returning, check each proposed claim's text against "
    "its structured scope; if another durable rule has a different scope, "
    "represent it separately, never hide that scope inside the text."
)

def _object(properties):
    return {"type":"object","properties":properties,
            "required":list(properties),"additionalProperties":False}

def _string():return {"type":"string"}
def _enum(*values):return {"type":"string","enum":list(values)}

def request_fields():
    """Construct one closed schema from documented DeepSeek strict types.

    Array sizes, identifier patterns, dates, uniqueness, and state-dependent
    checks are still enforced locally. Provider acceptance is not yet tested.
    """
    def claim():
        return _object({"key":_string(),"topic":_string(),"text":_string(),
            "epistemic":_enum("stated","reported","inferred"),
            "conditions":{"type":"array","items":_object({"key":_string(),"value":_string()})},
            "from":_string(),"until":_string()})
    schema=_object({"edits":{"type":"array","items":{"anyOf":[
        _object({"op":_enum("add"),"claim":claim()}),
        _object({"op":_enum("close"),"record":_string(),"at":_string()}),
        _object({"op":_enum("replace"),"record":_string(),"claim":claim()})]}},
        "nonpersistent":{"type":"array","items":_enum(*sorted(NONPERSISTENT))}})
    return {"tools":[{"type":"function","function":{"name":FUNCTION_NAME,
             "description":"Return proposed durable claim edits and nonpersistent labels; no execution.",
             "strict":True,"parameters":schema}}],
            "tool_choice":{"type":"function","function":{"name":FUNCTION_NAME}}}

def request_payload(case, *, prompt_variant="v1"):
    """Fixed synthetic request builder; does not call a provider."""
    prompts={"v1":PROMPT_NATIVE,"scope-v2":PROMPT_NATIVE_SCOPE_V2}
    if prompt_variant not in prompts:raise ValueError("unknown native prompt variant")
    data={"at":case["at"],"observation":case["message"],"claims":[
        {k:deepcopy(r[k]) for k in ("record","key","topic","text","epistemic","conditions","from","until")}
        for r in case["claims"]]}
    payload={"messages":[{"role":"system","content":prompts[prompt_variant]},
              {"role":"user","content":json.dumps(data,ensure_ascii=False,allow_nan=False)}],
              "max_tokens":512,"thinking":False,"temperature":0.1,**request_fields()}
    if len(json.dumps(payload,ensure_ascii=False,allow_nan=False).encode("utf-8"))>32768:
        raise ValueError("native request exceeds input budget")
    return payload

def _wire_claim(claim):
    if not isinstance(claim,dict) or set(claim)!={"key","topic","text","epistemic","conditions","from","until"}:
        raise ValueError("exact wire claim fields")
    if not isinstance(claim["until"],str):raise ValueError("wire end string required")
    pairs=claim["conditions"]
    if not isinstance(pairs,list) or len(pairs)>8:raise ValueError("bounded condition pair list")
    conditions={}
    for pair in pairs:
        if not isinstance(pair,dict) or set(pair)!={"key","value"}:
            raise ValueError("exact condition pair required")
        k,v=pair["key"],pair["value"];_name(k);_name(v)
        if k in conditions:raise ValueError("duplicate condition dimension")
        conditions[k]=v
    return {**deepcopy(claim),"conditions":conditions,
            "until":None if claim["until"]=="" else claim["until"]}

def decode_arguments(args,case,event):
    """Translate only this declared wire encoding, then run the full V5 preview."""
    if not isinstance(args,str) or not 1<=len(args.encode("utf-8"))<=MAX_OUTPUT:
        raise ValueError("bounded native proposal")
    raw=json.loads(args,object_pairs_hook=_unique)
    if not isinstance(raw,dict) or set(raw)!={"edits","nonpersistent"}:
        raise ValueError("exact native argument fields")
    if not isinstance(raw["edits"],list) or len(raw["edits"])>MAX_EDITS:
        raise ValueError("bounded native edit list")
    ops=[]
    for op in raw["edits"]:
        if not isinstance(op,dict):raise ValueError("native edit object")
        kind=op.get("op")
        if kind=="add" and set(op)=={"op","claim"}:
            ops.append({"op":"add","claim":_wire_claim(op["claim"])})
        elif kind=="replace" and set(op)=={"op","record","claim"}:
            ops.append({"op":"replace","record":op["record"],"claim":_wire_claim(op["claim"])})
        elif kind=="close" and set(op)=={"op","record","at"}:
            ops.append(deepcopy(op))
        else:raise ValueError("invalid native operation")
    legacy={"edits":ops,"nonpersistent":raw["nonpersistent"]}
    status,after,proposal=preview(json.dumps(legacy,ensure_ascii=False,allow_nan=False),case,event)
    return {"status":status,"after":after,"proposal":proposal,"applied":False,
            "semantic_quality":"unknown"}

def decode_result(result,case,event):
    """Do not infer a proposal from prose, malformed, truncated or mixed calls.

    A returned malformed response is a completed invalid proposal, not a
    transport timeout or a no-change result. Usage remains observable.
    """
    usage=_usage(result) if isinstance(result,dict) else {}
    def invalid(status):
        return {"status":status,"after":deepcopy(case["claims"]),"proposal":None,
                "applied":False,"semantic_quality":"unknown","usage":usage}
    if not isinstance(result,dict):return invalid("invalid_envelope")
    choices=result.get("choices")
    if not isinstance(choices,list) or len(choices)!=1:return invalid("invalid_envelope")
    choice=choices[0]
    if not isinstance(choice,dict) or choice.get("finish_reason")!="tool_calls":
        return invalid("invalid_envelope")
    msg=choice.get("message")
    if not isinstance(msg,dict) or msg.get("function_call") is not None:
        return invalid("invalid_envelope")
    content=msg.get("content")
    if content is not None and (not isinstance(content,str) or content.strip()):
        return invalid("invalid_envelope")
    calls=msg.get("tool_calls")
    if not isinstance(calls,list) or len(calls)!=1:return invalid("invalid_envelope")
    call=calls[0]
    if (not isinstance(call,dict) or call.get("type")!="function"
        or not isinstance(call.get("id"),str) or not call["id"].strip() or len(call["id"])>256):
        return invalid("invalid_envelope")
    fn=call.get("function")
    if not isinstance(fn,dict) or set(fn)!={"name","arguments"} or fn["name"]!=FUNCTION_NAME:
        return invalid("invalid_envelope")
    try:decoded=decode_arguments(fn["arguments"],case,event)
    except (ValueError,TypeError,UnicodeError,RecursionError,Conflict):
        return invalid("invalid_proposal")
    return {**decoded,"usage":usage}

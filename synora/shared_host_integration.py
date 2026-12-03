"""Prepare the permanent DeepSeek gateway hook from the existing reviewed host.

The original client stays in its credential-owning process. No credentials are
read by the integration generator; the original source invocation is reused.
"""
from __future__ import annotations
import ast
from pathlib import Path

def integrate(source,*,root,release,grant):
    if not isinstance(source,str) or "# SYNORA_SHARED_GATEWAY_V1" in source or "# SYNORA_LOCAL_PROBE_V1" in source:
        raise ValueError("unmodified host source required")
    root,release,grant=map(lambda p:str(Path(p)),(root,release,grant))
    if not all(p.startswith("/") for p in (root,release,grant)):
        raise ValueError("explicit local paths required")
    tree=ast.parse(source)
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="invoke")
    calls=[n for n in ast.walk(fn) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name)
        and n.func.id=="api" and len(n.args)==4 and not n.keywords
        and isinstance(n.args[0],ast.Constant) and n.args[0].value=="https://api.deepseek.com/chat/completions"
        and isinstance(n.args[2],ast.Constant) and n.args[2].value=="POST" and isinstance(n.args[3],ast.Dict)]
    if len(calls)!=1:raise ValueError("existing provider call shape changed")
    call=calls[0]
    fields={k.value:v for k,v in zip(call.args[3].keys,call.args[3].values) if isinstance(k,ast.Constant)}
    model=fields.get("model")
    for node in (call.args[1],model):
        if not isinstance(node,ast.Subscript) or any(isinstance(n,ast.Call) for n in ast.walk(node)):
            raise ValueError("unexpected configuration reference")
    main=[n for n in tree.body if isinstance(n,ast.If) and ast.unparse(n.test)=="__name__ == '__main__'"]
    if len(main)!=1 or not isinstance(main[0].body[-1],ast.Expr):
        raise ValueError("existing host main shape changed")
    last=main[0].body[-1]
    if not isinstance(last.value,ast.Call) or not isinstance(last.value.func,ast.Attribute) or last.value.func.attr!="serve_forever":
        raise ValueError("existing serve boundary changed")
    hook=[
        "# SYNORA_SHARED_GATEWAY_V1",
        "try:",
        "    import sys as _synora_sys",
        "    _synora_sys.path.insert(0, "+repr(release)+")",
        "    from synora.shared_model_gateway import start as _synora_start",
        "    _synora_model = "+ast.unparse(model),
        "    if _synora_model != 'deepseek-flash':",
        "        raise ValueError('configured model changed')",
        "    def _synora_complete(request):",
        "        payload = {'model': _synora_model, 'messages': request['messages'], 'stream': False, 'max_tokens': request['max_tokens'], 'thinking': {'type':'disabled'}, 'temperature': request['temperature']}",
        "        if request.get('response_format'): payload['response_format']=request['response_format']",
        "        return api("+ast.unparse(call.args[0])+", "+ast.unparse(call.args[1])+", 'POST', payload)",
        "    _synora_gateway = _synora_start("+repr(root)+", _synora_model, _synora_complete, "+repr(grant)+")",
        "except Exception:",
        "    print('Synora shared model gateway unavailable',file=__import__('sys').stderr)",
    ]
    lines=source.splitlines(keepends=True);indent=" "*last.col_offset
    lines[last.lineno-1:last.lineno-1]=[indent+x+"\n" for x in hook]
    result="".join(lines);compile(result,"<shared-model-host>","exec")
    return result


def extend_envelope(source,*,release,mode):
    """Extend a reviewed V1 hook without replacing its ordinary client.

    This is a source transformation only. No host configuration is evaluated
    and no request is sent. A distinct fixed callback selects the endpoint.
    Caller must separately authorize, back up, test and install the candidate.
    """
    from .shared_model_gateway import ENVELOPE_MODES
    from .decision_envelope import BETA_URL
    if not isinstance(source,str) or source.count("# SYNORA_SHARED_GATEWAY_V1")!=1 or "# SYNORA_DECISION_ENVELOPE_V1" in source:
        raise ValueError("reviewed V1 hook required")
    if mode not in ENVELOPE_MODES or not Path(release).is_absolute():
        raise ValueError("explicit envelope mode and release required")
    strict=mode.endswith(":strict")
    tree=ast.parse(source)
    hooks=[n for n in ast.walk(tree) if isinstance(n,ast.Try) and any(
        isinstance(x,ast.FunctionDef) and x.name=="_synora_complete" for x in n.body)]
    if len(hooks)!=1:raise ValueError("unexpected host hook")
    body=hooks[0].body
    fn=next(x for x in body if isinstance(x,ast.FunctionDef) and x.name=="_synora_complete")
    expected=ast.parse("""def _synora_complete(request):
    payload = {'model': _synora_model, 'messages': request['messages'], 'stream': False, 'max_tokens': request['max_tokens'], 'thinking': {'type':'disabled'}, 'temperature': request['temperature']}
    if request.get('response_format'): payload['response_format']=request['response_format']
""").body[0]
    if len(fn.body)!=3 or ast.dump(fn.args)!=ast.dump(expected.args) or any(
        ast.dump(x)!=ast.dump(y) for x,y in zip(fn.body[:2],expected.body)):
        raise ValueError("ordinary callback shape changed")
    ret=fn.body[2]
    if not isinstance(ret,ast.Return) or not isinstance(ret.value,ast.Call):
        raise ValueError("ordinary callback return changed")
    call=ret.value
    if (not isinstance(call.func,ast.Name) or call.func.id!="api" or len(call.args)!=4 or call.keywords
        or ast.dump(call.args[0])!=ast.dump(ast.Constant("https://api.deepseek.com/chat/completions"))
        or ast.dump(call.args[2])!=ast.dump(ast.Constant("POST"))
        or not isinstance(call.args[3],ast.Name) or call.args[3].id!="payload"
        or not isinstance(call.args[1],ast.Subscript)
        or any(isinstance(n,ast.Call) for n in ast.walk(call.args[1]))):
        raise ValueError("ordinary API call shape changed")
    starts=[x for x in body if isinstance(x,ast.Assign) and any(
        isinstance(a,ast.Name) and a.id=="_synora_gateway" for a in x.targets)]
    if len(starts)!=1:raise ValueError("gateway start missing")
    start=starts[0];v=start.value
    if (not isinstance(v,ast.Call) or not isinstance(v.func,ast.Name) or v.func.id!="_synora_start"
        or len(v.args)!=4 or v.keywords or not isinstance(v.args[1],ast.Name) or v.args[1].id!="_synora_model"
        or not isinstance(v.args[2],ast.Name) or v.args[2].id!="_synora_complete"
        or any(not isinstance(v.args[i],ast.Constant) or not isinstance(v.args[i].value,str)
               or not Path(v.args[i].value).is_absolute() for i in (0,3))):
        raise ValueError("gateway start shape changed")
    inserts=[x for x in body if isinstance(x,ast.Expr) and isinstance(x.value,ast.Call)
             and ast.unparse(x.value.func)=="_synora_sys.path.insert"]
    if len(inserts)!=1:raise ValueError("release import path missing")
    insert=inserts[0];a=insert.value.args
    if (len(a)!=2 or ast.dump(a[0])!=ast.dump(ast.Constant(0)) or not isinstance(a[1],ast.Constant)
        or not isinstance(a[1].value,str) or not Path(a[1].value).is_absolute()
        or insert.value.keywords):
        raise ValueError("release import path changed")
    endpoint=BETA_URL if strict else call.args[0].value
    # Reuse only the already-reviewed credential reference, not its value.
    lines=[
        "# SYNORA_DECISION_ENVELOPE_V1",
        "from synora.decision_envelope import request_fields as _synora_fields",
        "def _synora_envelope_complete(request):",
        "    fields = _synora_fields(strict="+repr(strict)+")",
        "    if set(request) != {'messages','max_tokens','thinking','temperature','tools','tool_choice'} or any(request.get(k) != v for k,v in fields.items()):",
        "        raise ValueError('invalid fixed envelope request')",
        "    if request['thinking'] is not False or request['temperature'] != 0.1:",
        "        raise ValueError('invalid envelope mode')",
        "    "+ast.unparse(fn.body[0]),
        "    payload.update(fields)",
        "    return api("+repr(endpoint)+", "+ast.unparse(call.args[1])+", 'POST', payload)",
        ast.unparse(start).rstrip(")")+", envelope_mode="+repr(mode)+", envelope_complete=_synora_envelope_complete)",
    ]
    # The existing ordinary callback and all host business logic remain intact.
    edits=[(start.lineno-1,start.end_lineno,[" "*start.col_offset+x+"\n" for x in lines]),
           (insert.lineno-1,insert.end_lineno,[" "*insert.col_offset+"_synora_sys.path.insert(0, "+repr(str(Path(release)))+")\n"])]
    src=source.splitlines(keepends=True)
    for lo,hi,replacement in sorted(edits,reverse=True):src[lo:hi]=replacement
    result="".join(src)
    compile(result,"<decision-envelope-host>","exec")
    return result

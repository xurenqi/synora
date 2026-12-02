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

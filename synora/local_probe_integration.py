"""Generate a minimal, opt-in local probe hook for the existing trusted API host.

Only the operator supplies the previously reviewed source. This module reuses
the existing provider call expression inside that host, not credential values.
It does not read configuration, files containing credentials, or environment.
"""
from __future__ import annotations
import ast
import re
from pathlib import Path

def integrate(source,*,root,module_path,unit):
    if not isinstance(source,str) or "# SYNORA_LOCAL_PROBE_V1" in source:
        raise ValueError("unmodified source required")
    root,module_path=str(Path(root)),str(Path(module_path))
    if not root.startswith("/") or not module_path.startswith("/") or not re.fullmatch(r"synora-model-probe-[a-f0-9]{8}\.service",unit):
        raise ValueError("explicit local scope required")
    tree=ast.parse(source)
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="invoke")
    calls=[n for n in ast.walk(fn) if isinstance(n,ast.Call) and isinstance(n.func,ast.Name)
           and n.func.id=="api" and len(n.args)==4 and not n.keywords
           and isinstance(n.args[0],ast.Constant) and n.args[0].value=="https://api.deepseek.com/chat/completions"
           and isinstance(n.args[2],ast.Constant) and n.args[2].value=="POST" and isinstance(n.args[3],ast.Dict)]
    if len(calls)!=1:
        raise ValueError("existing provider call shape changed")
    call=calls[0]
    fields={k.value:v for k,v in zip(call.args[3].keys,call.args[3].values) if isinstance(k,ast.Constant)}
    model=fields.get("model")
    # These are ordinary source references from the original provider invocation,
    # evaluated only by the credential-owning host during its usual execution.
    for node in (call.args[1],model):
        if not isinstance(node,ast.Subscript) or any(isinstance(n,ast.Call) for n in ast.walk(node)):
            raise ValueError("unexpected original configuration reference")
    main=[n for n in tree.body if isinstance(n,ast.If) and ast.unparse(n.test)=="__name__ == '__main__'"]
    if len(main)!=1 or not isinstance(main[0].body[-1],ast.Expr):
        raise ValueError("existing host main shape changed")
    last=main[0].body[-1]
    if not isinstance(last.value,ast.Call) or not isinstance(last.value.func,ast.Attribute) or last.value.func.attr!="serve_forever":
        raise ValueError("existing serve boundary changed")
    # Leave the original HTTP authorization, memory, and dispatch code untouched.
    indent=" "*last.col_offset
    hook=[
        "# SYNORA_LOCAL_PROBE_V1",
        "from pathlib import Path as _SynoraPath",
        "if (_SynoraPath("+repr(root)+") / 'enable').exists():",
        "    try:",
        "        import importlib.util as _synora_import",
        "        import re as _synora_re",
        "        _synora_spec = _synora_import.spec_from_file_location('_synora_probe', "+repr(module_path)+")",
        "        _synora_probe = _synora_import.module_from_spec(_synora_spec)",
        "        _synora_spec.loader.exec_module(_synora_probe)",
        "        _synora_model = "+ast.unparse(model),
        "        if not isinstance(_synora_model, str) or not _synora_re.fullmatch(r'deepseek[A-Za-z0-9._-]{1,100}', _synora_model):",
        "            raise ValueError('unexpected model identifier')",
        "        def _synora_complete(request):",
        "            payload = {'model': _synora_model, 'messages': request['messages'], 'stream': False, 'max_tokens': request['max_tokens'], 'thinking': {'type': 'disabled'}, 'temperature': request['temperature'], 'response_format': request['response_format']}",
        "            return api("+ast.unparse(call.args[0])+", "+ast.unparse(call.args[1])+", 'POST', payload)",
        "        with (_SynoraPath("+repr(root)+") / 'model.txt').open('x',encoding='ascii') as _synora_meta:",
        "            _synora_meta.write(_synora_model)",
        "        _synora_probe.start_once("+repr(root)+", "+repr(unit)+", _synora_complete)",
        "    except Exception:",
        "        print('Synora one-shot provider probe unavailable', file=__import__('sys').stderr)",
    ]
    lines=source.splitlines(keepends=True)
    lines[last.lineno-1:last.lineno-1]=[indent+x+"\n" for x in hook]
    patched="".join(lines)
    compile(patched,"<candidate>","exec")
    return patched

"""Offline CPU NLI adapter for the T30 contract. No automatic downloads."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import time

LABELS = ('entailment', 'neutral', 'contradiction')
SCHEMA = 'synora.ma.nli.v1'


def validate_pairs(data):
    if data.get('schema') != SCHEMA or not isinstance(data.get('pairs'), list):
        raise ValueError('invalid input schema')
    ids = set()
    for row in data['pairs']:
        if set(row) != {'id', 'premise', 'hypothesis'} or any(not isinstance(v, str) or not v.strip() for v in row.values()):
            raise ValueError('invalid pair')
        if row['id'] in ids:
            raise ValueError('duplicate ID')
        ids.add(row['id'])
    return data['pairs']


def label_order(config, explicit=None):
    names = explicit.split(',') if explicit is not None else [config.id2label.get(i, '') for i in range(3)]
    names = tuple(s.strip().lower() for s in names)
    if config.num_labels != 3 or len(names) != 3 or set(names) != set(LABELS):
        raise ValueError('ambiguous labels: supply documented --labels in logit order')
    return names


def scores(logits, order):
    if len(logits) != 3 or not all(math.isfinite(x) for x in logits):
        raise ValueError('invalid logits')
    e = [math.exp(x - max(logits)) for x in logits]
    return {name: v / sum(e) for name, v in zip(order, e)}


def manifest(folder):
    # Hash the exact local regular files. Reject links to avoid accidental inclusion of unrelated data.
    files = []
    for p in sorted(folder.rglob('*')):
        if p.is_symlink():
            raise ValueError('use a dedicated regular-file model directory, not a symlinked cache')
        if p.is_file():
            h = hashlib.sha256()
            with p.open('rb') as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b''):
                    h.update(chunk)
            files.append([p.relative_to(folder).as_posix(), h.hexdigest()])
    if not any(name.endswith('.safetensors') for name, _ in files):
        raise ValueError('local safetensors weights required')
    return hashlib.sha256(json.dumps(files, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def predict(pairs, tokenizer, model, order, batch, max_length):
    import torch
    result = []
    with torch.inference_mode():
        for i in range(0, len(pairs), batch):
            rows = pairs[i:i+batch]
            tokens = tokenizer([r['premise'] for r in rows], [r['hypothesis'] for r in rows], padding=True, truncation=False, return_tensors='pt')
            if tokens['input_ids'].shape[1] > max_length:
                raise ValueError('pair exceeds length limit; no silent truncation')
            logits = model(**tokens).logits.tolist()
            if len(logits) != len(rows):
                raise ValueError('output count mismatch')
            result.extend({'id': r['id'], 'scores': scores(v, order)} for r, v in zip(rows, logits))
    return result


def selftest():
    import tempfile
    import torch
    from types import SimpleNamespace
    n = 0
    def check(ok):
        nonlocal n
        assert ok
        n += 1
    def rejects(fn):
        try:
            fn()
        except ValueError:
            check(True)
        else:
            raise AssertionError('expected rejection')
    pair = {'id':'a', 'premise':'已完成', 'hypothesis':'任务完成'}
    pairs = validate_pairs({'schema':SCHEMA,'pairs':[pair]})
    check(pairs == [pair])
    rejects(lambda:validate_pairs({'schema':SCHEMA,'pairs':[pair,pair]}))
    rejects(lambda:validate_pairs({'schema':SCHEMA,'pairs':[{**pair,'gold':'neutral'}]}))
    cfg = SimpleNamespace(num_labels=3,id2label={0:'CONTRADICTION',1:'NEUTRAL',2:'ENTAILMENT'})
    order = label_order(cfg)
    check(order == ('contradiction','neutral','entailment'))
    rejects(lambda:label_order(cfg,'neutral,neutral,entailment'))
    rejects(lambda:label_order(SimpleNamespace(num_labels=3,id2label={0:'LABEL_0'})))
    s = scores([1000,999,998],order)
    check(abs(sum(s.values())-1)<1e-12 and s['contradiction']>s['entailment'])
    rejects(lambda:scores([0,float('nan'),0],order))
    def tokenizer(a,b,**kw):
        return {'input_ids':torch.ones((len(a),3),dtype=torch.long)}
    def model(**kw):
        return SimpleNamespace(logits=torch.tensor([[0.,1.,2.]]*len(kw['input_ids'])))
    p = predict([pair,{**pair,'id':'b'}],tokenizer,model,order,1,3)
    check([r['id'] for r in p]==['a','b'])
    check(all(r['scores']['entailment']>r['scores']['neutral'] for r in p))
    rejects(lambda:predict([pair],tokenizer,model,order,1,2))
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        rejects(lambda:manifest(root))
        f=root/'fixture.safetensors'; f.write_bytes(b'fixture only')
        a=manifest(root); check(a==manifest(root))
        f.write_bytes(b'changed'); check(a!=manifest(root))
    print(json.dumps({'passed':n,'backend':'synthetic logits on real torch CPU; no model inference'}))


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--selftest',action='store_true')
    ap.add_argument('--model-dir',type=Path)
    ap.add_argument('--input',type=Path)
    ap.add_argument('--model-id')
    ap.add_argument('--labels',help='comma-separated documented logit order')
    ap.add_argument('--batch',type=int,default=8)
    ap.add_argument('--max-length',type=int,default=256)
    args=ap.parse_args()
    if args.selftest:
        return selftest()
    if not args.model_dir or not args.model_dir.is_dir() or not args.input or not args.model_id or args.batch<1 or args.max_length<1:
        ap.error('local model directory, model ID, input and positive limits required')
    pairs=validate_pairs(json.loads(args.input.read_text(encoding='utf-8')))
    revision=manifest(args.model_dir)
    import torch
    import transformers
    from transformers import AutoTokenizer, AutoModelForSequenceClassification
    start=time.perf_counter()
    tokenizer=AutoTokenizer.from_pretrained(str(args.model_dir),local_files_only=True,trust_remote_code=False)
    model=AutoModelForSequenceClassification.from_pretrained(str(args.model_dir),local_files_only=True,trust_remote_code=False,use_safetensors=True).cpu().eval()
    order=label_order(model.config,args.labels)
    loaded=time.perf_counter()
    output=predict(pairs,tokenizer,model,order,args.batch,args.max_length)
    elapsed=time.perf_counter()-loaded
    print(json.dumps({'schema':SCHEMA,'model':args.model_id,'revision':'sha256:'+revision,'predictions':output,'runtime':{'torch':torch.__version__,'transformers':transformers.__version__,'label_order':order,'load_seconds':loaded-start,'inference_seconds':elapsed,'batch':args.batch,'max_length':args.max_length}},ensure_ascii=False))


if __name__=='__main__':
    main()

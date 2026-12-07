"""T8: common full-history benchmark. Synthetic data; no production access."""
import argparse
import json
from collections import Counter
from pathlib import Path

from chinese_benchmark import CASES, world, terms, scores
from ma import MA
from quality import QualityMA
from temporal import TemporalMA

OWNER = 'synthetic'
NULLS = ('冰川企鹅', '火星探测车', '量子芯片', '沙漠骆驼')


def load_encoder(model_dir):
    """Explicit local-only optional encoder. No fallback or remote download."""
    path = Path(model_dir).resolve(strict=True)
    if not path.is_dir():
        raise ValueError('model_dir must be a local directory')
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(str(path), device='cpu', local_files_only=True,
                               trust_remote_code=False)


def rankings(rows, edges, queries, encoder=None):
    ma, quality, temporal = MA(), QualityMA(), TemporalMA(horizon=1)
    candidates = [(ref, terms(text)) for ref, text in rows.items()]
    try:
        for ref, text in rows.items():
            ma.observe(OWNER, ref, text, 0)
            quality.observe(OWNER, ref, text, 0)
        for i, (a, b) in enumerate(edges):
            temporal.observe(OWNER, i, [(a, terms(rows[a])), (b, terms(rows[b]))])
        dense = encoder.encode(list(rows.values()), normalize_embeddings=True) if encoder else None
        out = {}
        for q in queries:
            result = {
                'lexical': [r for r, _ in temporal.recall(OWNER, terms(q), candidates, mode='lexical')],
                'ma_v01': [r['ref'] for r in ma.activate(OWNER, q, 0)],
                'ma_v02': [r['ref'] for r in quality.activate(OWNER, q, 0)],
                't1': [r for r, _ in temporal.recall(OWNER, terms(q), candidates)],
                't5_information': [r for r, _ in scores(rows, edges, q, 'information')[:3]],
            }
            if encoder:
                v = encoder.encode([q], normalize_embeddings=True)[0]
                similarities = [(r, float(s)) for r, s in zip(rows, dense @ v)]
                # Fixed exploratory threshold, not calibrated or optimized on labels.
                result['semantic_direct'] = [r for r,s in sorted(similarities,key=lambda x:-x[1]) if s>=.5][:3]
            out[q] = result
        return out
    finally:
        ma.db.close(); quality.db.close()


def evaluate(encoder=None):
    all_results = {}
    for hard in (False, True):
        totals = {}
        for case in CASES:
            q, paraphrase = case[:2]
            pair = []
            for swap in (False, True):
                rows, edges = world(case, swap, hard)
                ranked = rankings(rows, edges, (q, paraphrase, *NULLS), encoder)
                target = 'old-b' if swap else 'old-a'
                for kind, text in [('literal', q), ('paraphrase', paraphrase), *[('null', n) for n in NULLS]]:
                    for model, refs in ranked[text].items():
                        assert len(refs) <= 3 and set(refs) <= rows.keys()
                        s = totals.setdefault(model, {}).setdefault(kind, Counter())
                        s['n'] += 1
                        s['activated'] += bool(refs)
                        if kind != 'null':
                            s['top1'] += bool(refs and refs[0] == target)
                            s['top3'] += target in refs
                pair.append((ranked, target))
            for model in pair[0][0][q]:
                for kind, text in [('literal',q),('paraphrase',paraphrase)]:
                    s=totals[model][kind]
                    s['paired_top1']+=all(ranked[text][model][:1]==[target] for ranked,target in pair)
                    s['paired_top3']+=all(target in ranked[text][model] for ranked,target in pair)
                    s['pairs']+=1
        all_results['hard' if hard else 'normal']=totals
    return all_results


if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--model-dir',help='optional preinstalled sentence-transformers model directory')
    args=p.parse_args()
    encoder=load_encoder(args.model_dir) if args.model_dir else None
    print(json.dumps({'semantic_encoder': 'local' if encoder else 'not_run',
                      'results':evaluate(encoder)},ensure_ascii=False,indent=2))

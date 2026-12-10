# MA relevance CPU pilot — 2026-12-10

Executed on Tencent Cloud using the frozen production BGE encoder and isolated synthetic data; no inference API requests, no production deployment. Fixed training source: `7635b29c2b47d1b3bcd00c11dcbe7080f75eac7e`.

96 train / 32 development / 48 test query groups, 652 / 217 / 326 candidate pairs, 456 training preference pairs. Domains and query/statement template families are split. Test includes 38 answerable and 10 unanswerable groups. Runtime 5.239 seconds, excluding source download. Thresholds selected on development only.

| Model | Train Top-1 | Dev Top-1 | Test Top-1 | Test MRR | Test accepted correct (answerable) | Test false accept (unanswerable) |
|---|---:|---:|---:|---:|---:|---:|
| BGE cosine | 44/76 | 18/25 | 7/38 | 0.49737 | 0/38 | 0/10 |
| Trained linear head | 76/76 | 17/25 | 12/38 | 0.55157 | 0/38 | 1/10 |

Held-out Top-1 error counts: baseline topic 17, polarity 9, time 5; trained topic 14, polarity 7, time 4, relation 1. A modest rank improvement does not establish reliable semantic relevance: strong overfitting/domain and template shift, dev ranking declines, and calibrated acceptance fails. The comparison is to BGE cosine, not the complete deployed MA R1 ranking/feedback/graph. These are synthetic single-answer candidate groups, not external benchmarks or natural dialogue.

Verified job `da35ccc5-a110-4130-9c4c-45bc34bf0013` succeeded, readback `14bfb62f-ad2d-4b30-99ee-6dc8cab22b31` succeeded. Server artifacts in `/home/ubuntu/synora-research/ma-relevance-7635b29/pilot/`:
- data.jsonl (83481 bytes), SHA256 `b35d6a3c92fe1cac3801dae38684c50dd8bcc89516cb28cb970696fa69ecf49a`
- candidate.npz (17398 bytes), SHA256 `42489e3f79c33dc4b0fe9e1037fce46836f2f6f798e879bbd86b3d73fdb514b8`
- report.json (2460 bytes), SHA256 `90a4dcc3b0e70b188fb0c3d78262ad86640839b786362812b43856c37f62ce41`

Decision: retain as a failed deployment candidate. Next experiment should diversify wording and include relation entailment, polarity and category hard negatives, compare against actual MA R1 and a suitable pretrained reranker, and freeze a fresh independently generated held-out evaluation before training. Do not tune directly on this exposed test set or claim production accuracy from it. No need to increase epochs on the original training data.

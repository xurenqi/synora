# Fresh synthetic dialogue: M2 supplementary recall

Frozen corpus commit 303916115d17283018b38c58a904eedd63b88e25. Fixed evaluator and exporter path 1506bd6792cd7eb65f16205d7694ece984a6b828; fixed query clock 916318c41e1e860ac594064f5326521a70a71906. Both fixes were exporter errors before successful data extraction; no corpus, query or threshold changed. [Successful CI 48843304514](https://github.com/xurenqi/synora/actions/runs/48843304514), job 150188808335, artifact 16554128649 (38,100 bytes). Actual persistent MA, mixed lexical, labels and BM25 generated the synthetic graph packet. The original M2 sandbox was run locally, not uploaded.

- 50 synthetic user-style messages, 9 sessions, 17 queries (8 multihop, 3 exact positive controls, 6 no-target). Graph 210→224 nodes and 1688→1696 effective edges.
- Native packet SHA256 ea53a0f987422507de363f740295e1f34a25e693543de6eff1278f06871f2119. Original algorithms.py SHA256 4e5e61b8611f2ebb49be5d1cb392c5463f9ed480992a06868a348e3c74bb65b1. Local evaluate_fresh.py Git blob 53935b73e5ec9d239c998072e490134a7bcbeaef verified against remote.
- Keep the original primary top 5, allow at most 2 distinct supplemental candidates. Compare with the primary top 7 at equal candidate budget. All methods use the same source pool and visibility filter. Shared-source qualification requires two distinct candidate families reaching the same term, each with cumulative mass >= frozen theta; this is a heuristic, not proof of a true association. No target IDs used during selection.
- Primary is diagnostic equal RRF of MA-B/P and BM25, NOT the current serving joint ranker. No real BGE similarity used. Results are candidate retrieval only, not final response accuracy.

| Rank / candidate pool | Hits /11 | Deep hits /8 | Top1 /11 | No-target nonempty /6 | Extra candidate refs across negatives vs primary5 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Original MA/BM25 top5 | 4 | 1 | 1 | 6 | 0 |
| Label MA/BM25 top5 | 4 | 1 | 3 | 6 | 0 |
| Label MA/BM25 top7 | 6 | 3 | 3 | 6 | 9 |
| Primary5 + sparse, 2 extra | 5 | 2 | 3 | 6 | 7 |
| Primary5 + M2, 2 extra | 6 | 3 | 3 | 6 | 7 |
| Primary5 + sparse, shared-source qualification | 6 | 3 | 3 | 6 | 3 |
| Primary5 + M2, shared-source qualification | 6 | 3 | 3 | 6 | 3 |
| Sparse alone top5 | 5 | 3 | 1 | 5 | 6 |
| M2 alone top5 | 5 | 3 | 1 | 5 | 7 |

Primary top7 gains recording and camera cases (1,3). M2 supplemental gains recording and hiking map case (1,7); both shared-source channels gain the same two cases. M2 uniquely recovers hiking case vs primary top7 but sparse shared-source also recovers it. Neither shared-source M2 nor shared-source sparse beats equal-budget primary recall on this suite. All 3 exact controls remain top1 for primary label methods. False candidates persist in all 6 negative queries; a lower number of extra candidates is not calibrated abstention. Total edge traversals over all 17 cases 11746 sparse vs 16066 M2 (median 817 vs 1052). The incremental cost is ~36.8% edges on this tiny graph, not a production latency estimate.

Decision: preserve exact-label improvements; keep M2 experimental rather than enabling unconditional fusion. Supplementary retrieval remains promising, but online resonance has not shown independent advantage over qualified sparse spreading at fixed budget here. Do not tune on this set. Final comparison should use the existing BGE CPU encoder with verified model/tokenizer hashes and native serving joint/secondary ranking, not invent a new fusion or replace primary evidence. Existing production and user history were not accessed or modified; no paid model call.

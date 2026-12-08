# MA — Cross-session association on LoCoMo
2026-12-08. Independent noncommercial research. Frozen external data from snap-research/locomo, revision 3eb6f2c585f5e1699204e3c3bdf7adc5c28cb376, data/locomo10.json blob d95b872480b413d935821fdc3c84f8a8f5f29e73 (CC BY-NC 4.0, no dataset or weights redistributed). Same 1527 eligible questions, 405 multiple-evidence, 326 evidence spanning at least two sessions, 5882 turns, ten conversation archives. Reproduced previous BM25 and adjacency anchors as necessary controls, no other repeated tests. Cross-session is a gold-defined evaluation stratum, not a feature available at inference.

Construct per-turn sparse L2-normalized TF-IDF vectors (1+log tf times BM25-style IDF, text and speaker). Each turn chooses its three highest cosine neighbors in different sessions; reciprocal removes one-sided edges. Hybrid interleaves immediate within-session neighbors with reciprocal remote neighbors per seed. Shuffled remote preserves outgoing edge count and each edge's target session but replaces target with a random different turn sampled without duplicates in that source's adjacency list (seed 719+conversation index; random replacement may coincide with original). All graph construction uses text and session membership only, not questions or gold evidence. Offline full archive, not streaming incremental learning. All methods retain ceil(k/2) lexical seeds, expand one hop in seed order, fill via BM25. Same k records, not equal tokens. Methods fixed before execution; no threshold training. 

| k | Method | All /1527 | Multi-all /405 | Cross-all /326 | Cross mean evidence recall | Mean word count |
|---|---|---:|---:|---:|---:|---:|
|10|BM25|732|31|22|22.94%|260.5|
|10|adjacency|828|39|15|22.52%|262.3|
|10|remote|661|22|19|19.27%|244.2|
|10|reciprocal|680|25|21|19.92%|249.6|
|10|hybrid|816|39|18|23.08%|257.4|
|10|remote shuffled|639|15|13|16.89%|254.9|
|20|BM25|806|47|33|29.13%|528.2|
|20|adjacency|929|61|30|31.31%|524.8|
|20|remote|764|41|29|26.51%|488.9|
|20|reciprocal|772|42|29|26.57%|500.5|
|20|hybrid|922|63|32|31.12%|514.7|
|20|remote shuffled|745|33|24|25.36%|509.2|

Remote edges total 17646; reciprocal 8476 directed edges. Remote graph exceeds session-matched random control but does not exceed BM25 on complete retrieval or cross-session completeness. Hybrid improves cross-all compared to adjacency by 3 at k10 and 2 at k20, but loses overall and does not exceed BM25 cross-all. At k10 simple adjacency raises total complete by 96 while losing 7 cross-complete relative to BM25; hence aggregate gains hide a failure subgroup. No causal attribution beyond tested policy: reserve-half strategy may discard useful direct evidence, and remote cosine similarity is not a learned experiential association. One random control, English model-generated human-verified benchmark reused for exploration, no held-out external set, no significance claim, no actual token or downstream ACE measurement. Cross-session labels are not actual temporal distance in days. No NLI model execution. Word counts use same tokenizer including speaker, only cost proxies.

Actual JS isolate 5379ms including graph construction and evaluation, excluding reads. Source blob b382837e2ffe9985d5cd53dc68ab4d1efba5a36f, 5123 characters read back. Previous anchors, budget and dedup assertions passed. Standalone Node CLI not independently executed. Reproduce: node locomo_remote_links.mjs /path/to/locomo10.json. 

Decision: do not adopt remote nearest-neighbor graph or reciprocal/hybrid policy as default. Next distinguish loss of direct candidates from weak bridge selection via protected direct retrieval and query-conditioned bridge scoring; compare equal record and word budgets, independent conversation calibration and repeated shuffled controls, then external validation. More edges are not proof of better association. No production, ACE, user data, Codex branch or model API changes.

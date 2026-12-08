# MA — Protected direct recall and query-conditioned bridge selection
2026-12-08. Independent noncommercial research. Frozen LoCoMo revision 3eb6f2c585f5e1699204e3c3bdf7adc5c28cb376, data/locomo10.json blob d95b872480b413d935821fdc3c84f8a8f5f29e73, CC BY-NC 4.0. Same 10 archives, 1527 eligible questions, 326 cross-session questions. Reuse previous BM25, adjacency and TF-IDF top3 cross-session edges; no labels used in ranking. Compare 11 fixed policies: direct, adjacency/remote/combined bridge with 5 or 8 protected direct records, combined bridge sorted by query BM25, plus residual query-term coverage bonus (IDF of query terms not covered by seeds), and global residual reranking without graph. For word budget, seed cap 50%/80% of 260 tokenizer words, greedy fit, then expansion, then direct fallback. Greedy skips over records that do not fit. No fixed record count under word cap; zero-score records can fill spare budget. Word count includes speaker, not LLM tokens. Bridge methods use both local and remote top3 edges, no reciprocal restriction. No actual learned graph, no model inference.

| Policy | Complete @10 | Cross @10 | Complete @260 words | Cross @260 |
|---|---:|---:|---:|---:|
| BM25 |732|22|728|20|
| adjacency 5 |828|15|796|11|
| adjacency 8 |829|20|799|18|
| remote 5 |661|19|644|15|
| remote 8 |707|20|697|16|
| bridge 5 |757|21|734|20|
| bridge 8 |739|21|735|19|
| residual 5 |753|20|733|19|
| residual 8 |740|21|734|19|
| global residual 5 |725|23|708|17|
| global residual 8 |732|22|716|19|

Denominators 1527 and 326. Word budget near equal actual words: BM25 395505, adj8 395515 across all questions; respective records 17161 and 18876. Same word budget not same computational cost. Cross-session unbounded candidate-pool diagnostic: direct top10 complete 22, direct top5 13, seeds+all local neighbors 20, seeds+all remote neighbors 22, seeds+both 32. These candidate-pool sizes vary and are not equal-budget outcomes. Even unrestricted one-hop combined pool misses at least one gold on 294/326; retrieval candidate generation is a larger bottleneck than just choosing the best bridge. At record budget, overall adjacency5 vs BM25 loses 63 originally complete and gains 159; bridge8 loses 11 and gains 18. More protected direct records helps reduce cross-session losses but does not beat direct retrieval there. Query-conditioned ranking and residual term bonus do not establish an advantage over simple adjacency. 

Exploratory conversation split (first five 756 questions, latter five 771; not fresh independent holdout since earlier experiments already used entire corpus): choose best complete count on first five, tie cross count. Both budgets select adjacency5, latter five complete 414 vs BM25 361 @10, cross 7 vs 11 of 168; @260 complete 399 vs 360, cross 5 vs 11. All methods and test results visible; no generalization or significance claim. No repeated random control this round; retained prior frozen controls. 

Actual JS isolate 11417ms including graph building/evaluation, excluding retrieval. Source blob b419a71835db8df95066eff97db8861899576306, 6462 chars verified; standalone Node CLI not separately executed. Prior BM25/adjacency/remote anchors and budget/dedup assertions passed. Reproduce: node locomo_bridge_budget.mjs /path/to/locomo10.json.

Decision: retain cheap local adjacency as candidate research baseline; preserve direct recall, reject current remote and residual bridge as default. Next investigate missing evidence via query decomposition / distinct evidence facets and external benchmark independent of LoCoMo, rather than tune more graph quotas on reused data. No production, ACE, real user data, Codex branch or inference API changes; pretrained NLI remains untested.

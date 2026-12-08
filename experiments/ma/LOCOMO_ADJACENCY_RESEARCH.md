# MA — External LoCoMo evidence retrieval: chronological adjacency
2026-12-08. Independent noncommercial research, no production MA/ACE changes.
Data: Maharana et al., Evaluating Very Long-Term Conversational Memory of LLM Agents, ACL 2024 (https://aclanthology.org/2024.acl-long.747/); https://github.com/snap-research/locomo/blob/3eb6f2c585f5e1699204e3c3bdf7adc5c28cb376/data/locomo10.json, Git blob d95b872480b413d935821fdc3c84f8a8f5f29e73. Upstream license CC BY-NC 4.0 verified from LICENSE.txt (blob fe463e0f7888bbf8b82e42d55f5743508ddafb7e); no dataset text or weights redistributed or production use. Model-generated, human-verified dialogue benchmark, not actual private conversations. Ten separate conversation archives, 5882 turns, 1986 annotated questions. Excluded category 5 (446), empty evidence (4), and questions whose evidence identifiers did not all match archive turns (9); 1527 eligible, 405 with >1 unique evidence ID. No answer, category, summary, observation or evidence labels used for ranking; labels used only for eligibility and evaluation. All turns of same conversation available, offline QA not streaming. Text + speaker tokens, no images or dates supplied to ranker. Missing visual context and evidence coverage limit interpretation.

Fixed methods before execution: word-token BM25 k1=1.2,b=.75, unique query terms, all turns rank (zero-score ties by chronological index); expansion retains ceil(k/2) seeds, uses their immediate previous/next turns within session, seed order and previous-first tie, fills remaining from BM25. Same procedure with one deterministic shuffled order within each session (seed 7103+conversation index). No cross-session edges, no learned predictive graph, no threshold fitting or tuning. Identical number of returned records k=5/10/20, not identical token budget or computational cost. Full evidence means every unique annotated turn retrieved; annotations may not exhaust all valid evidence. This is evidence retrieval only, not QA accuracy, spontaneous associative recall or downstream ACE utility.

| k | method | any /1527 | all /1527 | mean evidence recall | all for multiple evidence /405 |
|---|---|---:|---:|---:|---:|
|5|BM25|764|632|45.07%|15|
|5|adjacency|852|718|50.75%|21|
|5|shuffle|701|579|41.18%|11|
|10|BM25|891|732|52.57%|31|
|10|adjacency|985|828|58.74%|39|
|10|shuffle|817|663|47.65%|17|
|20|BM25|989|806|58.06%|47|
|20|adjacency|1115|929|66.43%|61|
|20|shuffle|958|782|56.36%|38|

At k=10, all-evidence improvement 96/1527 (+6.29 percentage points); all ten conversations improve in counts (base→adjacent): 68→83,44→47,74→79,95→110,90→95,56→64,70→79,93→115,72→77,70→79. Multi-evidence all still only 39/405. k=20 adjacency all 929/1527 vs BM25 806. True order better than single shuffled control; not a statistical significance test, only ten conversation clusters, not independent per-question samples. Does not establish long-distance association or a novel learned mechanism, since local neighboring turns often describe same event. No BGE comparison or matched token budget; English benchmark, Chinese transfer not established. No claim of improved model answers. Preserve this cheap structural baseline; next compare multi-hop/long-distance text-linked expansion at same budget, examine per-conversation splits and multi-evidence failure, repeat shuffled controls and token budgets before adopting anything. Avoid fitting thresholds on this dataset.

Actual JS isolate 890ms excluding data retrieval, no standalone Node CLI execution. Source blob a11aee1269fd40f5af1bfe3cbaa38fc4d18582ff, 4709 characters read back. Counts, unique IDs and return budget assertions passed. Reproduce: node locomo_adjacency.mjs /path/to/locomo10.json (exact Git blob enforced). Pretrained NLI still unavailable, not retried; no inference API calls, user history, production, ACE or Codex branch modifications.

# MA — Contextual event representations on LoCoMo
2026-12-08. Independent noncommercial research, no production modifications.
Frozen LoCoMo revision 3eb6f2c585f5e1699204e3c3bdf7adc5c28cb376, data/locomo10.json blob d95b872480b413d935821fdc3c84f8a8f5f29e73 (CC BY-NC 4.0; no dataset redistributed). Same 5882 turns, 1527 eligible questions, 326 cross-session questions, 3116 directed cross-session gold evidence pairs. Reused benchmark, not independent holdout.
Representation comparison: raw speaker+text TF-IDF with linear TF, fixed original archive DF; context1 includes previous and next turn, context2 includes two each side, past2 only two preceding turns, random2 samples matching neighbor count from same session without replacement. Center weight 1, neighbor .5, L2 normalization. No cross-session context windows. Build top10 cross-session cosine links, no questions or gold labels used in graph. Gold-seed diagnostic only measures reachability. This representation differs from previous text-only logarithmic-TF diagnostic, so compare within this run.
| Representation | H@1 /3116 | H@3 | H@10 |
|---|---:|---:|---:|
| raw |98|248|542|
| context1 |107|236|521|
| context2 |111|248|519|
| past2 |99|224|472|
| random2 |63|148|350|
Actual retrieval: BM25 speaker+text, protected 80% direct seeds then expansion via each contextual graph, local adjacency or interleaved local and context2; fill via BM25. Only original turns returned, contextual text used as index features, not evidence. Record cap 10 or regex word cap 260, not actual tokens.
| Policy | Complete @10 /1527 | Cross @10 /326 | Complete @260 | Cross @260 |
|---|---:|---:|---:|---:|
| BM25 |732|22|728|20|
| adj8 |829|20|799|18|
| context1 |705|21|700|17|
| context2 |708|25|701|18|
| past2 |710|22|703|17|
| random2 |704|21|698|17|
| context2_adj8 |768|23|752|17|
Context windows improve some first-rank pair hits, not H@10; actual context beats one random-context control but does not establish robust advantage over raw representations or direct retrieval. Raw graph evaluated for pair reachability, not separately as a retrieval policy in this run (prior remote8 used top3 and different TF, so not matched). Context2 cross-complete gains three at record budget, loses two at word budget relative to BM25. No robust gain; local adjacency remains strongest overall. Context dilution is a plausible explanation, not experimentally isolated causal mechanism. Future-window features are retrospective offline, past2 tests causal local window only, full archive DF and graph still offline. No participant/object identity resolution or true event extraction implemented. No significance, answer quality or ACE benefit measured.
Actual JS tool isolate 86157ms including graph building/evaluation, not retrieval-only latency. Source readback blob 12a502bea33c9fee2087b3fd62666ae24580fd60, 5705 characters. Prior anchors, pair stratum and budget assertions passed; standalone Node CLI not independently executed. Reproduce: node locomo_contextual_event_links.mjs /path/to/locomo10.json.
Next: stop widening context windows; preserve center and neighbor signals separately and investigate explicit identity/role linkage with independently annotated data and a matched raw-graph baseline. LongMemEval acquisition and pretrained NLI remain unresolved, not retried here. No production, ACE, Codex branch, real user data or model API changes.

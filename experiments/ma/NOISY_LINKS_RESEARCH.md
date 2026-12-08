# MA T26 — Noisy and text-derived association links
2026-12-08. Independent research. Frozen T25 corpus, 48 records and 48 queries, from commit 93bfb15f1237925a28406883224f44f17fc5fffe, blob 9f63e3d312fb5ede81fd977da02e451f9de787bb. Same COW dictionary blob 66e1993d2580281e2e5b41a2a1e76173a9aa75e6, original license notice preserved, no redistribution of dictionary. Actual JS isolate executed in 557 ms excluding data retrieval, not server performance. Source readback blob 5e492c908c2d4c94b5ccf1feb9edc9ae7ac4ddbe, 12627 characters; standalone Node entry not separately executed.

Same T25 hybrid rank and oracle verifier. Four selection policies, cap six returned records: flat top6; top3 then outgoing links then fill from rank; same but reciprocal links only; reserve top4, one candidate per top3 anchor prioritized by reciprocity then lower outdegree then ID, fill rank. All use the same cached ranks; no gold query key for expansion. The verifier still receives gold proposition and record authority/polarity, so false certainty caused by unrelated linked records is largely prevented by construction. This is a retrieval experiment, not validation of actual end-to-end reasoning.

Graphs: perfect bidirectional true pairs; independent 50% pair dropout; two distinct random wrong outgoing links per record in addition to perfect links; mixed dropout and wrong edges; reciprocal wrong hub with one randomly chosen node and all nodes outside its group; text graph built without proposition labels by each record's highest positive-scoring other record via the same hybrid lexical ranking. Perfect and text deterministic one run; four corruption conditions each 100 seeds sharing underlying corpus, query set and corresponding seeds. 19,296 condition-query instances, not independent queries. No graph learning from real feedback. All methods compared on same graph draws. Edge precision is correct directed edges / all directed edges pooled across draws; dropout retains perfect precision but loses recall. Edge errors in wrong2 are asymmetric by design, so reciprocity has an inherent advantage that need not generalize to correlated or symmetric errors.

Mean correct states out of 48 / false definite states / conflict correct out of 12:
| Graph | edge precision | flat | expand | reciprocal | reserve |
|---|---:|---|---|---|---|
| perfect |1|42/2/8|44/0/10|44/0/10|44/0/10|
| drop50 |1|42/2/8|42.98/1.02/8.98|42.98/1.02/8.98|42.98/1.02/8.98|
| wrong2 |.333333|42/2/8|43.06/.19/10|43.98/.05/10|43.85/.15/9.85|
| mixed |.201995|42/2/8|42.04/1.23/8.98|42.96/1.07/8.98|42.95/1.17/8.93|
| hub |.342857|42/2/8|44.02/.10/10|44.02/.10/10|44/0/10|
| text |.468085|42/2/8|43/0/10|44/0/10|44/0/10|

T25 anchor reproduced (flat 42, perfect expansion 44, zero false certainty); no duplicate records, six-record cap, graph read-only assertions passed. Text graph has 47 directed edges, 22 same-proposition. Similarity is an inexpensive unsupervised construction, not semantic evidence or verified link quality. Reciprocal text expansion reaches same state count as perfect graph but does not imply graph equivalence or general robustness. Hub barely changes results here because every true pair remains and oracle filters other propositions; not proof of hub resistance. Mean results may hide poor seeds; no uncertainty intervals or significance claims. Same small authored set used to choose graph mechanisms; no external holdout. Record cap is not equal total compute, text graph construction all-pairs ranking work not separately benchmarked.

Next: retain this frozen benchmark, add separately authored cross-time, supersession, duplicated-source and symmetric false-link cases; evaluate actual relation/authority/polarity verifier rather than further optimizing oracle. Compare independently frozen semantic encoder when accessible. No T1–T24 rerun, no production, ACE, real user history or inference API changes.

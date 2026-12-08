# MA T21 — COW prior versus character BM25
2026-12-08. Independent exploratory experiment. No production, ACE, personal history, or inference API changes.

Actual GitHub connector data: omwn/omw-data wns/cow/wn-data-cmn.tab blob 66e1993d2580281e2e5b41a2a1e76173a9aa75e6. Full license notice included in source; no redistribution of dictionary. 59,983 terms of JS UTF-16 length 2–8. New manually authored 24 natural-style Chinese episodes, 48 positive queries (two per episode), 12 ambiguous/absent queries. Authored together with methods before running, not blind or externally annotated, some themes overlap T20. All 24 episodes compete. Actual JS isolate run 101 ms, excluding retrieval; not production benchmark. Standalone Node wrapper not run. Source readback blob d0d593c375f279be9d7982ab97f756cb4fc69192, length 7535 JS characters.

Character bigram overlap versus BM25 (k1=1.2,b=.75, unique query grams), dictionary-only and hybrid BM25+0.5*lexical bonus. Lexical bonus sums per query dictionary term the strongest nonidentical shared-synset IDF score divided by geometric mean of the two terms' synset degrees; exact term matches skip bonus. Automatic substring enumeration after punctuation removal, not validated segmentation; overlapping terms can double count and cross punctuation. Gate score>=1 and top margin>=25% of score. Gate scales differ among methods; not matched-FPR calibration. Conservative tie rank; zero score is unranked. Count invariant passed.

| Method | Top1 | Top3 | MRR | Accepted correct/wrong/abstain | Negative accepted |
|---|---:|---:|---:|---:|---:|
| overlap | 25 | 34 | .611111 | 25/5/18 | 5/12 |
| BM25 | 29 | 34 | .656250 | 25/5/18 | 5/12 |
| hybrid | 33 | 42 | .774306 | 31/5/12 | 5/12 |
| lexical only | 15 | 17 | .333333 | 15/2/31 | 3/12 |

Hybrid added six correct accepted queries, including doctor/大夫, grandfather/爷爷; two previously zero/unranked laptop repair queries get misleading computer/customer-list top candidates, both rejected. Negated bicycle query retrieves excluded bicycle-light event; generic phrasing 办理护照 retrieves bank episode via 办理. Some ambiguous negative labels are a conservative design requirement, not unique objective ground truth. Top1 ranking is not the same as acceptance. Dictionary improves ranking on this small set but no significance or natural-history generalization established; no BGE comparison. Next separate candidate activation from evidence validation, use independent negation/ambiguity and unrelated-query test set, compare at matched false acceptance rate and eventually frozen BGE. No tuning on these results or production integration. T1–T20 not rerun.

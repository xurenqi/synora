# MA T20 — Chinese Open WordNet lexical prior

2026-12-08. Independent research; no production or ACE changes.

## Data and method
COW from https://github.com/omwn/omw-data/tree/main/wns/cow, path wns/cow/wn-data-cmn.tab, GitHub-reported blob 66e1993d2580281e2e5b41a2a1e76173a9aa75e6, 2,031,837 JS string characters. License blob dd93bdbef1b02d59000256b53d80cf98d59ab3de; the full notice is preserved in cow_prior.mjs. No dictionary redistribution. OpenHowNet full data remains unavailable; this is a synonym/synset experiment, not a sememe experiment. Container DNS resolution failed; data was actually read through the GitHub connector. The experiment function ran in a JS tool isolate in 192 ms (not a server benchmark); standalone Node wrapper is provided for reproduction, not independently run here. Source readback blob bc745e21919aaa6b99bcfccb20843bfc98e49078, 9547 characters.

79,797 lemma rows, 61,525 distinct words, 42,300 synsets, 9,718 polysemous words. Degree p95=3, max=22. Lexicographically sorted vocabulary, every 101st word (610), one-hop neighbor counts median/p95/max=1/8/33; two-hop union=1/25/120. This is a deterministic sample, not an unbiased population estimate.

24 hand-written events, 24 exact queries, 27 reformulations, 12 ambiguous or absent-history queries. All 24 compete. Words manually segmented; independent natural corpus not used. Per query term, max matching event term, then average. Exact=1; character bigram Jaccard; hard shared synset=1; soft=0.8*shared/sqrt(degree_a*degree_b). All methods require top score >=0.30 and margin >=0.10; heuristic, not calibrated. Reformulations can retain exact terms. 28 unique query terms absent from lexicon. No neural baseline.

| Method | Exact correct | Reformulation correct/wrong/abstain | Reformulation top3 | Negative accepted |
|---|---:|---:|---:|---:|
| exact | 24/24 | 16/0/11 | 16 | 0/12 |
| char | 24/24 | 16/0/11 | 17 | 0/12 |
| hard | 24/24 | 21/2/4 | 24 | 0/12 |
| soft | 24/24 | 20/1/6 | 24 | 0/12 |

Hard and soft both incorrectly select software installation when queried with computer + repair; hard additionally selects it for clock + repair. The lexical relationship is not a verified event. Count conservation and OOV exact-match assertions passed. No prior T1–T19 rerun; no claims of significance or production performance.

Next: use independent natural Chinese queries with frozen evaluation, compare BM25 and frozen encoder, preserve edge provenance and distinguish sense-specific evidence from lexical priors; evaluate whether a dictionary adds value beyond encoder. OpenHowNet data terms and retrieval still unresolved. ACE remains sole routing controller.

# MA T25 — Four-state evidence benchmark and bounded link completion
2026-12-08. Independent exploratory research; no production or ACE changes.

New frozen authored corpus: 24 proposition groups (6 each known, denied, unknown, conflict), 48 Chinese records and 48 queries (two paraphrases per proposition). All 48 compete; no real personal history. Verified, tentative and unrelated statements, proposition IDs and polarity are manually annotated. Conflict pairs represent unresolved same-scope reports, not supersession. Denied means explicit supported negation, not universal proof of nonexistence. Unknown means no verified support. Gold state independently listed by author and checked against the full annotated corpus; not a blind external benchmark.

Actual COW data from GitHub connector blob 66e1993d2580281e2e5b41a2a1e76173a9aa75e6. License preserved in source, no dictionary redistribution. JS isolate executed in 213 ms excluding retrieval, not production benchmark. Source readback blob 9f63e3d312fb5ede81fd977da02e451f9de787bb, 11877 characters. Node entry not separately run. T21-style char bigram BM25 and hybrid with 0.5 lexical bonus; strictly positive scores, deterministic ID tie break. Top1/3/6 vs three initial candidates plus same-proposition linked records up to total six, fill remaining budget with ranked candidates. Expansion uses retrieved records' preassigned key, not the gold query key. Verifier is an oracle for query proposition, record relation, authority and polarity; ignores unrelated and tentative evidence, classifies only retrieved subset. It cannot infer those labels from natural text. No learned graph or actual BGE comparison. Total corpus scan/ranking work not bounded by six; budget counts returned records only, not CPU or token costs.

| Retrieval | State correct /48 | False definite state | Conflict correct /12 | All verified evidence /36 |
|---|---:|---:|---:|---:|
| BM25/1 |22|10|0|10|
| BM25/3 |38|2|8|26|
| BM25/6 |39|2|8|27|
| BM25/3+linked |41|0|10|29|
| hybrid/1 |24|10|0|12|
| hybrid/3 |41|2|8|29|
| hybrid/6 |42|2|8|30|
| hybrid/3+linked |44|0|10|32|

At equal six-record cap, hybrid linked improves 42->44 and conflict 8->10; false definite states 2->0. Hybrid linked misses plant, passport, concert ticket and green parcel paraphrases; all abstain as unknown. Unknown 12/12 for all methods is largely guaranteed by oracle verified labels and cannot support real-world unknown detection claims. Single-record retrieval structurally cannot establish two-record conflict. Complete evidence metric excludes 12 unknown queries. Full annotated corpus, empty input, order invariance and returned record budget assertions passed. Links are perfect by construction, same author, only two records per proposition, no noisy links or large-history tests. No claim of statistical significance or real performance.

Next freeze this benchmark; test imperfect or learned association links, group ambiguity, same entity but different time/scope, explicit supersession and copied evidence; compare on same record and compute budgets. Eventually add independent natural language evidence verifier and BGE/Gemini candidate, do not treat oracle labels as production features. No T1–T24 rerun; no production, ACE, real personal data or model API changes.

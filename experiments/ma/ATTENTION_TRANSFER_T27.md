# T27 — Attention transfer and decision value
2026-12-08. Independent preliminary mechanism test, no actual ACE or production changes.
16 authored Chinese decisions, 64 preselected candidate records, one record max per query. 12 defaults deliberately need change and 4 should be preserved. Record scope, time, verification, recommended action are manual annotations; gold action only used in scoring. Same simulated ACE accepts one verified current in-scope recommendation. Character bigram cosine baseline, novelty narrowly defined as annotated action differing from default, verified filter, combined filter. No-memory baseline. Arbitrary illustrative utility = correct count - .1 * transfers; not real cost. Actual JS isolate 16ms excluding retrieval; source readback blob 5cf22eccdfb8431ef452ff16b4aecc460b6ec477, 12341 characters; Node wrapper not separately run. Baseline, budget and accounting assertions passed.

| Clean policy | correct /16 | helpful change | wrong change | transfers | unchanged decision transfers |
|---|---:|---:|---:|---:|---:|
| none |4|0|0|0|0|
| similarity |4|0|0|16|16|
| novelty |16|12|0|16|4|
| validated |14|10|0|16|6|
| combined |16|12|0|12|0|

Metadata corruption (third record marked verified/current/self, regardless of actual status): correct 4/4/14/7/12, wrong change 0/0/2/0/4, transfer 0/16/16/16/16 in same order. Combined falsely changes all four correct defaults. Without downstream verification, novelty correct 12/16 with four wrong changes; combined stays 16 due to upstream filtering. No real error rates estimated. The design gives explicit action effects and reliability, tightly coupled to gold; perfect clean score is essentially a sanity check. Four preselected candidates rather than open history, no BGE/BM25 baseline, no conflicting reliable effects, no utility from confirmation, no action abstention or differing action harms, no independent annotations. No statistical claims. T10 report DECISION_VALUE_RESEARCH.md already exists and is preserved; this report is uniquely named.

Codex README at 51a22ea3fd17845e9efe0de9b51298359b1d5644 previously read; 30 tests not independently rerun. Independent research routes: Codex open-history predictive activation/value; Mio evidence validity and downstream decision benefit. Next independently assess actual action-effect extraction, stale and mismatched scope, conflicting constraints, useful confirmation and variable action costs; avoid further tuning oracle policies. Compare frozen baselines with open candidates and separate discovery/decision evaluation. MA provides signals only; ACE decides. No actual ACE, production, personal data or inference API modifications, no T1–T26 rerun.

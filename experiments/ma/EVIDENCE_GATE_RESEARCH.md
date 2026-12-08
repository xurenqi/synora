# MA T22 — contrast scope and evidence gating

2026-12-08. Isolated exploratory research. No production, ACE, personal history or inference API changes.

Reuses COW GitHub-reported blob 66e1993d2580281e2e5b41a2a1e76173a9aa75e6. License preserved in source; no dictionary redistribution. Actual JS isolate run 133 ms excluding data retrieval, not a production benchmark. Node wrapper not separately run. Source readback blob 12030081d48fa22d73748cdf0ac9e33de86f8dde, 9866 characters.

24 new manually authored episodes, all compete. Calibration: 8 positive and 8 negative queries. Held-out: 24 positive and 16 negative queries, positive target episodes disjoint from calibration targets; same corpus, same author, shared contrast templates. Not independently annotated or blind. Methods use T21-style character bigram BM25 + 0.5 lexical bonus. Scope variant recognizes only an initial 不是...，而是/是... construction and retrieves with its affirmative clause; does not resolve general negation. Gate variant additionally requires greedy nonoverlapping matched query spans (literal or dictionary) and minimum coverage; these are not independent sources or factual evidence. Grid thresholds selected only on calibration, same cap <=1/8 negative accepts, maximize correct then minimize wrong and false accepts. Actual calibration false accept counts differ, so not exactly matched FPR.

| Method | Chosen score/margin/min spans/coverage | Calibration correct/wrong/abstain/negative accepts | Held-out correct/wrong/abstain/negative accepts |
|---|---|---|---|
| raw | 6/.1/0/0 | 6/0/2/0 | 17/1/6/2 |
| scope | 3/.6/0/0 | 8/0/0/1 | 24/0/0/0 |
| scope+gate | .5/.6/2/.25 | 5/0/3/0 | 22/0/2/0 |

Positive contrast cases: 2/6, 6/6, 4/6 correct; plain 13/16,16/16,16/16; intrinsic negation 2/2 all. Negative explicitly excluded events accepted: 2/6,0/6,0/6. Ambiguous and absent cases all rejected for all variants. Raw example: "不是足球踢进窗户，而是篮球扔进屋顶" selects excluded football episode. Scope correct. Additional gate loses two correct contrast queries. Scope assertion and count/calibration assertions passed.

Perfect held-out scope score reflects narrow artificial distribution with rule-matched templates, not general negation handling. Thresholds and scope changes jointly affect performance; not a fixed-threshold causal ablation. Sample too small to claim zero FPR or statistically established benefit. Next: fixed-threshold ablation and independent paraphrases, nested negation, negative properties describing real experiences, corrections, quoted speech and mixed topics; preserve candidate signals but distinguish source-supported claims. No BGE comparison yet. Do not add extra gate or deploy on these results. T1–T21 not rerun.

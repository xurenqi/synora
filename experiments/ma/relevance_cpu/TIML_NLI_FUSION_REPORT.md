# TimlMemBench NLI auxiliary fusion — 2026-12-10

Data: TimlMemBench official Chinese canonical questions, CC BY 4.0, https://github.com/lyirs/TimlMemBench. Reused previously hash-verified six train worlds (54 questions) and three dev worlds (26 questions). No holdout read, no private data, no paid API. Only candidate content and query used as inputs. The experiment uses heuristic polar question rewrite (excludes many open-ended and conditional queries, rejects nested question particle), not a general hypothesis generator. Preliminary coverage 13/54 train and 8/26 dev; tightened rule to reject compound markers plus final 吗, final eligible 12/54 and 7/26. Does not consume answer labels, gold/forbidden reserved for fitting and scoring. No rewrite validation at scale. Same R1 content-only baseline as prior timl_train.py (blob ea1e8fd7c0c3e22b9f7793233d6ab2f3ac968813).

Frozen source commit ad4f5b612f8609867c9ac76d844df969508c0059, timl_nli_fusion.py blob 33490ec1973399dec75471c8ddb51f71b094a563. Baseline generation task 5594bbac-a6c2-4077-9acc-8626ab188f58 succeeded 15s. NLI and fit task 7fa33a50-1e3a-4968-801d-20069d600783 succeeded exit 0 (41s); reused original Erlangshen weights and existing independent CPU runtime. NLI computed entailment and contradiction probabilities on first five R1 candidates for eligible queries (60 train, 35 dev pairs); no hard rejection. Compared fixed additive residual (.5,.5) on normalized R1 scores and pairwise logistic residual fit on 48 train positive-negative preferences, equal per-question weight, L2=.1. Learned coefficients entailment -.105179, contradiction +.320567 (not general polarity calibration). All other queries and positions beyond top5 untouched. No dev coefficient tuning.

| Dev metric | R1 | Fixed | Learned |
|---|---:|---:|---:|
| Top1 (answerable) |21/23|21/23|21/23|
| Complete top3 |23/23|23/23|23/23|
| Gold items top3 |24|24|24|
| MRR |.956522|.956522|.956522|
| Forbidden top1 |1/7|1/7|1/7|
| Forbidden top3 |6/7|6/7|6/7|
| Any ranking change (all 26) |0|1|0|

Eligible dev subset 7 answerable, all methods top1 6/7, complete top3 7/7, MRR .928571, forbidden top1 1/3 and top3 3/3. Training top1 40/45, complete top3 42/45, all methods same; fixed rerank one regression and one improvement and forbidden top1 2/6 -> 3/6. Learned rerank two training ordering changes, no metric gain. Baseline R1 still superior cost-benefit. Median NLI per pair .306s train/.335s dev; serial five candidate extra inference ~1.65s for eligible question at this batch, 19.81s and 11.53s actual summed inference; excludes integration and service overhead. No live latency guarantee.

Result /home/ubuntu/synora-research/timl-public-train-ce53ad0/nli-fusion-ad4f5b6/fusion_report.json SHA256 21fbbf86a71d1a5f3429235261c2d761d4ddf65c8f9c036b0f0ee95c93588056. Do not deploy current fusion. NLI may be useful for contradiction/consistency checks between statements or after retrieval; not equivalent to relevance. Limited to 7 eligible dev questions and high baseline ceiling; no claim that NLI never helps. Next: broaden official train/dev worlds beyond current 54/26, address open-ended retrieval via subject/relationship representation or query-aware relation features, test independently; maintain 92 untouched holdout questions and avoid repeated parameter tuning or unnecessary model calls. No production modification, persistent process, or release.

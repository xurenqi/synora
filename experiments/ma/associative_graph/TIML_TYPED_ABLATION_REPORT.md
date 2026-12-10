# Typed relation ablation and learned activation weights — 2026-12-10

Reuse official TimlMemBench Chinese canonical 94 train / 57 dev, 17 worlds, 153 documents (CC BY 4.0, https://github.com/lyirs/TimlMemBench, fixed upstream 447b195344a2feaf995176446379e60632831f94). No new data, no holdout read. Existing typed.db SHA256 19256b16d9888a478f6d63aa870fb6c569f592028ede426ed9c88b9e42757bd7 opened read-only, original data and 13 metadata file hashes verified, cached R1 ranks reused. No graph rebuild or encoder computation.

Source 365480c9aaf9f5180a37e08d36216b70a8445152, blob ac74e2bcfd01985bca0e0db7ec93dc97cf8f80e0. Transfers 3041137e-d66c-4e5d-aa80-5da998f36489 and 9c74dac2-5507-4e24-9bc9-428826f9def1 succeeded; exact source hashes verified. Actual task c2c5314a-fbe8-4e83-aaa7-a6ac21a1f711 succeeded exit 0. Report /home/ubuntu/synora-research/ma-graph-0d31121/typed-ablation-v1/report.json SHA256 8270de844294091f160021e5f6c73168fdc510f18fc70738f9c48cb5053ed696.

## Method
Preserve first 1 or 3 R1 results, append 2 at equal budget. Reciprocal R1 rank offset. Separate one-hop common evidence, related attribute, directional next-version, and -.5 ended interval prior on explicit current question. Fixed unit-weight ablations and prior combined max support + time. Fit projected nonnegative logistic residual on train only, L2=.015, 1200 iterations. Equal question total pair weight; explicit gold>forbidden weight1, gold>unlabelled and unlabelled>forbidden weight .25. Unlabelled preferences are weak supervision, not verified negatives. 1+2 pairs 252 (1 gold/forbidden,165 gold/unlabelled,86 unlabelled/forbidden). Learned coefficients [0.1621523498,0,0,1.6849028978]. 3+2 pairs 43 (28 gold/unlabelled,15 unlabelled/forbidden), coefficients [.6039443477,0,.1958924997,1.7500434383]. No learned subject or conflict weights; not per-edge continual learning.

## Results
Columns added gold / added forbidden / complete questions, per-question regressions and improvements relative to R1 tail.

| 1+2 policy | train (80 answerable) | dev (50 answerable) | dev regress/improve |
|---|---|---|---|
| R1 |14/8/76|8/9/48|0/0|
| prior combined |14/4/76|8/4/48|1/1|
| time only |14/4/76|9/3/49|0/1|
| evidence only |14/8/76|8/9/48|1/1|
| attribute only |14/8/76|8/10/48|1/1|
| version only |14/8/76|8/9/48|0/0|
| graph only |14/8/76|8/10/48|1/1|
| learned |14/4/76|9/3/49|0/1|

IMPORTANT: train-only rule tied prior combined/time-only/learned and selected prior_selected by iteration order, not learned or time-only. This incidental tie-break is a limitation, not evidence prior policy is better. The time-only and learned dev gains are diagnostic on previously exposed dev, not independently selected or confirmed. 3+2 train time only/learned gold2 forbidden1 complete78 (R1 2/2/78); selected time_only. All dev methods gold2 forbidden2 complete50/50. Attribute-only train loses one gold in 3+2. Prior combined 1+2 regression q008_group_ordering_phrase world0083 (unknown time, R1 [6,7,2] -> [6,7,5], gold2 lost); improved q005_current_entry_rule world0085 (now, [5,0,9] -> [5,6,9], gold6 added). Time prior alone reproduces or exceeds combined benefit, so no demonstrated unique graph propagation gain. Time-only and learned reduce forbidden additions 9→3 (66.7%) and add one gold on this dev, but not a new independent evaluation. Source validity metadata benchmark-provided, not extracted automatically.

Decision: prioritize time/source validity as independent feature; retain typed network for complementary evidence research, no deployment. Avoid choosing .5 or learned based on reused dev. Next freeze a simplicity-preferring selection rule on future training data, expand unseen official train/dev worlds or a public multi-hop benchmark with larger distractor pool, assess evidence relations genuinely necessary to answer queries; separately evaluate source-aware extraction before production. 92 untouched holdout questions remain unused. No paid calls, private data, production change or persistent training.

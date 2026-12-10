# TimlMemBench public supervised pilot — 2026-12-10
Source: [TimlMemBench](https://github.com/lyirs/TimlMemBench), CC BY 4.0; reviewed fictional Chinese benchmark. Selected 6 train worlds (54 questions, 540 candidate pairs, 51 positive and 7 explicit forbidden labels), 3 dev worlds (26 questions), 3 previously untested holdout worlds (22 questions). This is a subset, not the complete official benchmark. The 12 data digests are pinned in timl_train.py (Git blob ea1e8fd7c0c3e22b9f7793233d6ab2f3ac968813). Input is content-only, no gold or forbidden labels supplied as input features. No tuning on holdout. OCNLI and LCQMC excluded pending license suitability.
Fit job e925ebb9-4a6b-41ff-b817-fcf176576072 succeeded (15.219s); frozen test job e1b991b4-181c-4c1e-9370-41a8711ef890 succeeded (4.143s), independent server directory /home/ubuntu/synora-research/timl-public-train-ce53ad0. Source blob verified, reused existing isolated source and installed CPU dependencies; no production changes or paid calls.
| Metric | Dev R1 | Dev candidate | Holdout R1 | Holdout candidate |
|---|---:|---:|---:|---:|
| Top1 |21/23|21/23|12/18|10/18|
| Complete top3 |23/23|21/23|16/18|10/18|
| MRR |.956522|.913043|.814815|.583333|
| Forbidden top1 |1/7|1/7|3/9|2/9|
| Forbidden top3 |6/7|2/7|6/9|4/9|
| No-gold selected |3/3|2/3|4/4|3/4|
| Total selected |78|33|66|34|
Dev chose alpha=0, beta=0, forbidden cutoff=.55: ranking residual inactive; unfiltered candidate equals baseline on holdout. Hard suppression reduces forbidden exposure but loses useful evidence. Only 7 explicit forbidden examples; do not deploy or conclude general superiority. This is R1 feature scoring, not full live MA/ACE or an end-to-end response evaluation. Candidate SHA256 a2f692d8453350670e981487ffd8590f6193a41228f8eec8e303221c978e76fc (unchanged by test); fit_report.json 83aa33c2611274017c24052c5c390186a6529c9235497812f785ecf694a238db; test_report.json fc565c5adf0ff0c0022bfe5392f34b4e1e419239f074e55f1434d6cbbe887d42.
Next: scale official train/dev, prioritize subject, relation, temporal/negation distinctions and paired hard negatives; separate relevance and suppression, require non-decreasing useful recall on dev, avoid tuning exposed holdout. Preserve R1. 52/144 holdout questions now evaluated across two disjoint pilots, 92 remain (not all evaluated under the same method). No persistent training process.
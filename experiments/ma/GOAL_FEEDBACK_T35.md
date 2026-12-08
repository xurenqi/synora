# T35 — Goal-conditioned value from simulated feedback
2026-12-08. Independent research only.
Frozen T34 archive blob 8271c8f3da781780d5d413bb69c14dcde90bcba2; T35 new paraphrases blob 53ae460a806654d664c722ac29a1fe2eabde3d8a committed before scoring at dda2894e8e1b8096cb058e36cd54454119e1952e. 36 records, 36 original positive goal contexts as simulated feedback opportunities, 48 new contexts (36 paraphrases of positive goals and 12 implicit conversational continuations). Same episodes and author, not independent or blind, not real feedback. For implicit continuation all selected records assigned -1 by author; subjective hypothetical cost rather than explicit opt-out or actual user reaction. Positive grades inherit T34. All 36 documents compete at inference; off-episode candidates assigned zero on positive contexts. Training feedback samples only from the three known same-episode candidates, so collection is easier than real open-history feedback and no negative implicit contexts used for training.

Character bigram cosine query/context baseline; per-record mean reward or context-similarity weighted reward (grade/2), added to query+context score with shrinkage w/(1+w). No fixed intent classes; no learned semantic representation. Optional abstention requires nonzero feedback weight and mean reward >=.5, heuristic not calibrated. At most one record. Uniform selection of one of three candidate feedback labels per training context (36 labels, 100 deterministic seeds), or all three (108 labels, one run). Reused test contexts across seeds, not 4800 independent tests. No test labels used in scoring. Cold-start stress removes feedback of the target episode for each test case but keeps other-episode feedback, not a separately trained generalizable model.

| Method | Useful /36 | Unwanted /12 | Off-episode /48 | Net grade |
|---|---:|---:|---:|---:|
| Query |10|10|0|12|
| Combined |16|11|4|23|
| Mean, 36 feedback (100-seed mean) |5.36|12|28.27|-.36|
| Conditioned, 36 |16.88|11.87|6.93|23.56|
| Conditioned abstain, 36 |2.78|1.70|5.44|3.86|
| Mean, 108 |13|12|17|16|
| Conditioned, 108 |17|12|9|23|
| Conditioned abstain, 108 |6|2|9|10|

Cold-start mean/conditioned/conditioned-abstain useful 0/15/0, unwanted 12/12/1, net -12/19/-1, off-episode 48/11/10. Conditioned gain is marginal, full feedback does not improve net over combined; unconstrained historical rewards can overpower current relevance. Abstention trades off most useful choices to reduce unwanted recalls. Negative examples absent in learning: cannot infer negative utility from positive-only feedback. More feedback not shown to solve semantic mismatch. No claim of significance, actual downstream benefit, generalized goal understanding or calibrated scores.
Actual JS isolate 3189ms excluding reads; scorer blob c3d7c4dbefdfe141f197a8d2abf63bda0a42c900, 3719 chars, read back; standalone Node CLI not separately run. Counts and feedback-budget assertions passed. Reproduce: node goal_feedback_t35.mjs context_value_t34.json goal_paraphrases_t35.json.
Next: separate candidate relevance from expected utility; explicitly represent no-transfer alternative and use independently observed or independently annotated intervention outcomes (both useful and harmful), compare against no-feedback baseline and cold start. Do not tune this toy corpus further or treat simulated reward as evidence of user preference. Pretrained NLI still pending; no production, ACE, Codex branch, real data or inference API changes.

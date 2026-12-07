# T11 — Endogenous predictive signals and value of evidence

Independent synthetic proof of concept. Context, cue, outcome, and a noisy extra evidence observation are categorical and supplied by a simulator; context discovery, semantic representation, actual raw-history recall and learning from unobserved outcomes are not solved. This is a separate small conditional association model, not a modification of T9/SCAM or production ACE. No API calls or real data.

Learn Laplace-smoothed context-conditioned transition counts and an evidence channel from independent observations. At decision time, compute predictive entropy, difference from the pooled conditional distribution, and expected improvement in zero-one accuracy from an additional observation:
V = sum_e max_y P(y|context,cue) P(e|y,context,cue) - max_y P(y|context,cue).
Decide before observing e, use the observation only if the route requests it. Evaluation outcomes never update the model. Synthetic cost .12. Counts are actual observations, not hand-assigned decision features. This is a known-channel Bayesian calculation with estimated probabilities, not proof that a language model can estimate its own uncertainty.

Actual Python execution, source git blob bcb9787dbce5a914b3bb686623915bd79d6e5183. Run python experiments/ma/endogenous_signals.py. Initial interactive test failed because the dynamically executed class could not be pickled; replaced that test with exact comparison of both count arrays' bytes, then executed successfully. Train 12000 (seed 20261208); test 16000 (seed 20261209); all test policies use same rows. Conditional context 0:
cue 0 entropy .339, contextual discrepancy .445, gain .000;
cue 1 entropy .993, discrepancy .044, gain .354;
cue 2 entropy .634, discrepancy .334, gain .000;
cue 3 entropy 1.000, discrepancy .005, gain .003.
Thus large contextual discrepancy or entropy alone need not justify paying for extra evidence.

Results (sampled accuracy, fraction of requests for evidence, net utility):
direct (.7215,0,.7215)
always (.8065,1,.6865)
entropy > .8 (.8065,.4944,.7472)
value > .12 (.8069,.2481,.7771)
Evidence reliability reversed, same paired test draw, unchanged policy:
direct (.7215,0,.7215)
always (.6066,1,.4866)
entropy (.6066,.4944,.5472)
value (.6069,.2481,.5772).
Both learned count arrays remain byte-identical after evaluation; reversing observed target/evidence labels with the same cue/context reverses the tested conditional distribution. Note: the reversal check does not assert equal evidence marginals for every cell; evidence labels are also reversed. The explicit simulator exposes independently labeled outcomes and evidence at training time; production cannot assume such supervision or observe counterfactual outcomes. Binary argmax ties use NumPy's deterministic ordering in this simulation only, not an MA retrieval policy. No evidence of real Chinese memory quality or production performance. Next: test reliability change detection using independently observable outcomes, sample-efficient adaptation, and partial feedback; consider how to derive candidate evidence value from an actual MA while retaining one controller (ACE). Do not deploy or modify ACE.

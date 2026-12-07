# T10 — Value of additional cognition (independent experiment)

Scope: synthetic decision simulation only, not a production ACE policy or an implementation of SCAM. No history, API calls, actual MA signals, or deployment. The existing ACE in 724628b9 predicts route labels; this experiment instead estimates the outcome of a choice. Separate hypothetical direct response and additional cognition; no mapping to production route IDs.

Run: python experiments/ma/decision_value_benchmark.py (NumPy). Local executed source blob 3c93ba5ce4a65c45e9d5cf161eae25fdf51a0d26. Synthetic uniform activation s, mismatch d, available evidence v, conflict h. Cost of additional cognition fixed at 0.12 synthetic utility units. The world defines success probabilities; only randomly logged action outcomes are used for fitting separate least-squares models. Full features intentionally include the simulator's polynomial interaction family, so near-oracle performance is a best-case sanity check, not independent evidence of real-world usefulness. No real reward labels, no claim of calibrated probabilities. Oracle expected utility is computed from simulator probabilities, not observable in production.

Training 30,000, seed 20261208; independent held-out 20,000, seed 20261209. Results (sampled accuracy, extra cognition frequency, expected net utility, expected regret):
- direct .5684, 0, .5701, .0243
- always .6162, 1, .4981, .0964
- strength > .5 .6016, .4986, .5450, .0495
- strength learned .5684, 0, .5701, .0243
- without activation .6187, .2502, .5908, .0036
- full learned .6179, .2246, .5943, .0002
- oracle .6183, .2208, .5944, 0

64.16% of high-activation (> .8) examples have no positive expected net gain from additional cognition, and 6.43% of low-activation (< .3) examples have positive expected net gain. The no-activation ablation is close to full, so the incremental MA signal value is modest in this simulation. Accuracy alone does not measure cost-aware decisions.

Stress shift reverses availability dependence while preserving observed features. Full learned utility .5563 versus direct .5701 and oracle .5948. Same held-out seed (paired comparison). Training size stress, 20 seeds and same held-out set: n=200,1000,3000,30000 mean utility .5696,.5855,.5915,.5942, respectively; SD .0160,.0061,.0016,.0002. Do not interpret repeated evaluation of one synthetic test set as independent real-world validation.

Next: derive observable and time-aligned signals from a separately validated MA; measure incremental value against existing ACE features, test confounded logged outcomes and out-of-distribution gating. Preserve route eligibility, explicit commands, and default routing; no online exploration is authorized by this experiment. An MA activation score is not a reward and assistant self-generated claims are not independent outcome evidence. Use shadow evaluation and appropriately collected randomized/sandbox evidence, rather than treating teacher imitation or unobserved alternatives as causal proof. Reference: Russell & Wefald, Principles of metareasoning (1991), https://doi.org/10.1016/0004-3702(91)90015-C ; Li et al., unbiased offline contextual bandit evaluation, https://proceedings.mlr.press/v26/li12a.html .

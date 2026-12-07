# T16 — Latent association predictions updated by external observations

## Scope and actual execution

Standard-library Python synthetic experiment. Final source executed in Python, git blob SHA-1 d356c17fc5902c796895cc4df3e7a82a270deac3, elapsed 4.166 seconds for the entire experiment on that environment (not a production benchmark). Run: python experiments/ma/latent_external_field.py. This round does not independently reproduce T1–T15. No real data, API calls, ACE edits, or production deployment.

The model learns context-conditioned cue -> bridge and bridge -> outcome transitions from independently supplied episodes. Each source/context/layer retains a window of 32 observations, with additive 0.5 smoothing per outcome. The query-local forecast is P(y|c,x) = sum_b P(b|c,x) P(y|c,b). The query does not update any state, maintain cross-turn activation, retrieve raw records or generate an external action. The external observation arrives after prediction, independently of a retrieval decision. Independence is a caller-supplied flag, not inferred provenance. Context and concept IDs are explicitly supplied in the simulator, not discovered in natural language.

20 seeds, 512 initial observations per seed, 3 phases of 800 online test observations, 48,000 test tasks per condition. Four conditions share seeds and many underlying draws, and policies are paired; do not add counts as independent test sets. Context 1 changes its cue-to-bridge mapping in the middle phase and returns to the old mapping in phase 3. Context 0 and bridge-to-outcome mapping remain stable. Each transition has a 10% uniform resampling chance. External observation probabilities 1, .1, or 0 are simulation assumptions. Phase 2 targets are predicted before the episode is revealed; no same-query label leakage. Tied maxima get fractional expected accuracy. Comparators: frozen context model, context-conditioned two-hop model, pooled two-hop model, context-conditioned direct cue-to-outcome model, uniform. Each direct or two-hop conditional table uses the same per-source window, not equal total storage.

## Final executed results

Phase 1 / 2 / 3 accuracy:

| Condition | Frozen context | Adaptive context two-hop | Adaptive pooled | Adaptive context direct | Uniform |
|---|---|---|---|---|---|
| Stable, 100% external observation | .8561/.8582/.8592 | .8561/.8582/.8592 | .4431/.4494/.4477 | .8561/.8582/.8592 | .25/.25/.25 |
| Drift, 100% | .8561/.4504/.8592 | .8561/.7914/.7919 | .4431/.4365/.4416 | .8561/.7910/.7921 | .25/.25/.25 |
| Drift, 10% | .8561/.4504/.8592 | .8561/.4522/.8408 | .4437/.3656/.4136 | .8561/.4529/.8402 | .25/.25/.25 |
| Drift, 0% | .8561/.4504/.8592 | .8561/.4504/.8592 | .4488/.2867/.4501 | .8561/.4504/.8592 | .25/.25/.25 |

Drift phase 2, 100% observed: frozen model log loss 1.6148 nats, entropy 1.0212 bits; adaptive two-hop log loss .6945 nats, entropy 1.1130 bits; direct .7020 nats/.9791 bits. At 10% observation adaptive two-hop log loss 1.2336 nats, entropy 1.1695 bits. In the stable condition frozen phase 2 entropy is also 1.0212 bits, so a confident fixed model can become wrong without a corresponding change in its internal uncertainty.

Assertions passed: identical concept marginals with altered links give different predictions; repeated queries and explicitly unverified inputs leave state exactly unchanged; normalized unseen-context prediction; bounded window; no-external-observation frozen/adaptive equivalence. The rejection test only checks the explicit flag, not real-world taint detection.

## Interpretation and next step

External observations independent of retrieval can avoid the specific selective-observation trap in earlier toy tasks, if relevant new observations actually arrive. In sparse observation they may not suffice. This is a latent transition forecast, not evidence of autonomous thoughts or memory recall. The single-hop comparator essentially matches two-hop accuracy; do not claim a multi-hop advantage. Next isolate compositional transfer to unseen cue/outcome combinations and predictions under novel links with both equal-budget direct baselines and provenance controls; then evaluate whether predictive surprise, context conflict, and uncertainty from a validated MA improve ACE decisions. Keep query-local activation separate from learned persistent association statistics. Preserve raw history in any future integration; this toy stores no raw records. No deployment.

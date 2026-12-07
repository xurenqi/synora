# T19 — Covariance-aware weak-evidence aggregation

2026-12-08. Executed in the Python analysis environment with NumPy 2.3.5. Complete script elapsed 0.921 seconds in that run, not a production benchmark. Git blob computed from executed source: 1f2697c94224d4829fa925365c0d498c571ab231. Run: python experiments/ma/parallel_covariance.py. Weight normalization and metric accounting assertions passed. Earlier T1–T18 execution claims not independently reverified this turn.

## Protocol

64 synthetic Gaussian signal sources, four possible target directions, four groups of 16 sources. Half of sources receive +.5 mean shift in the correct direction on positive tasks. Null tasks have no mean shift. Four noise regimes: independent; globally shared correlation .25; within-group correlations (0,.1,.6,.9) with independent groups; reversed groups. Per regime 2000 null tasks for fitting and separate 4000 null tasks for threshold calibration; six test conditions each use 10000 positive and 10000 null tasks, paired across strategies. Total generated 144000 tasks, one fixed seeded generator, not multiple independent experiment replications.

Equal = arithmetic average; GLS = fit a shrunk covariance matrix from null observations, solve Cw=1, clip negative weights and normalize. This is a nonnegative clipped GLS heuristic, not the exact constrained optimizer. Shrinkage .05 fixed for this experiment. Null covariance estimation assumes the four target coordinates can be pooled. Both methods use the 95th percentile of the top-two margin on a separate null calibration set for the training regime. Robust_equal uses the largest equal-weight threshold across all four prespecified calibration regimes, including regimes that may not be known in deployment; this is a conservative reference, not a guarantee under unknown shift. No test labels enter the fitted weights or thresholds. Informative source subset chosen by simulator; not known to fit. No actual graph, provenance resolution, recall or ACE decision.

## Actual output

Columns forced top1 / accepted correct / accepted wrong / abstain / null FPR:

| Fit regime | Test regime | Signal subset | Policy | Forced top1 | Hit | Wrong | Abstain | FPR |
|---|---|---|---|---:|---:|---:|---:|---:|
|independent|independent|first|equal|.8129|.2899|.0048|.7053|.0534|
|independent|independent|first|gls|.8050|.2847|.0049|.7104|.0538|
|independent|independent|first|robust_equal|.8129|0|0|1|0|
|independent|shared|first|equal|.3970|.2607|.3400|.3993|.5877|
|independent|shared|first|gls|.3947|.2590|.3405|.4005|.5890|
|independent|shared|first|robust_equal|.3970|.0304|.0223|.9473|.0468|
|shared|shared|first|equal|.3836|.0322|.0257|.9421|.0489|
|shared|shared|first|gls|.3952|.0332|.0238|.9430|.0486|
|shared|shared|first|robust_equal|.3836|.0322|.0257|.9421|.0489|
|blocks|blocks|first|equal|.4691|.0501|.0229|.9270|.0527|
|blocks|blocks|first|gls|.8480|.3063|.0014|.6923|.0435|
|blocks|blocks|first|robust_equal|.4691|.0060|.0014|.9926|.0038|
|blocks|blocks|last|equal|.4721|.0519|.0223|.9258|.0516|
|blocks|blocks|last|gls|.3410|.0231|.0276|.9493|.0482|
|blocks|blocks|last|robust_equal|.4721|.0056|.0013|.9931|.0032|
|blocks|reversed_blocks|first|equal|.4688|.0527|.0230|.9243|.0577|
|blocks|reversed_blocks|first|gls|.4546|.2675|.2374|.4951|.4787|
|blocks|reversed_blocks|first|robust_equal|.4688|.0061|.0014|.9925|.0045|

Learned GLS group weight shares for blocks: [.6171,.2521,.0640,.0668]. It heavily favors less correlated sources, which is advantageous if those sources carry signal and harmful if the informative groups are highly correlated. Null distribution changes can also cause severe miscalibration. The robust equal threshold abstains on all independent positive tasks in this run; low FPR alone is not success.

## Decision

Do not use covariance suppression as a generic MA recall rule. Dependence and informativeness are distinct; source correlation is not proof of duplicated provenance. Next test independently learned reliability/directional signal estimates and provenance-aware aggregation, with held-out shifts and abstention accounting; then move toward real association-network signals, rather than treating Gaussian experiments as language validation. Preserve learned evidence separately from query-local activation. No real data, model API calls, production changes or integration with ACE.

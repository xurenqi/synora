# T18 — Parallel weak evidence and source dependence

Executed in Python/NumPy this turn, 1.769 s for the complete experiment excluding the earlier exploratory run. Source Git blob SHA-1 a9cf18b13bbac86818b7746b0b36c6c4aeaa0e12. Reproduce: python experiments/ma/parallel_weak_signals.py.

This tests a synthetic evidence aggregation mechanism, not human thought, actual MA graph propagation, recall, or production ACE. Four competing targets, 16 or 64 known latent sources, unit-variance Gaussian noise, +0.5 mean signal for the correct target in half of sources. Additional exact copies of the final (noise-only) source. Shared common-mode noise induces pairwise source correlation 0.25 in selected conditions. Known source identity is supplied by the simulator. The unique strategy uses original source rows as an oracle deduplication baseline; the exact-copy assertion separately implements ID-based deduplication. Conflicting copies and unknown source ancestry are not solved.

For each source count, 10,000 independent null calibration tasks set the 95th percentile top-two margin threshold separately for max, raw sum, unique sum. Thresholds frozen across distribution shifts within that source count. Five conditions per count, each 10,000 positive and 10,000 null tasks. Same tasks shared by three policies. Total 220,000 generated tasks including calibration; one seeded random stream, not multiple independent experimental replications. Exploratory parameters and distributions, no claim of calibrated real-world uncertainty. Positive-task forced top-1 accuracy, accepted correct (hit), accepted wrong, abstention, null FPR all reported below. Hit+wrong+abstention=1 up to rounding. Max = strongest evidence per target; sum = unweighted sum over all rows; unique = sum once per known source.

| Sources | Copies | Common correlation | Method | Forced top1 | Hit | Wrong | Abstain | Null FPR |
|---:|---:|---:|---|---:|---:|---:|---:|---:|
|16|0|0|max|.4071|.0355|.0244|.9401|.0459|
|16|0|0|sum/unique|.5524|.0815|.0156|.9029|.0449|
|16|32|0|max|.3998|.0314|.0273|.9413|.0494|
|16|32|0|sum|.2902|.2319|.5459|.2222|.7796|
|16|32|0|unique|.5541|.0801|.0148|.9051|.0498|
|16|128|0|max|.4071|.0344|.0264|.9392|.0552|
|16|128|0|sum|.2632|.2479|.6968|.0553|.9404|
|16|128|0|unique|.5535|.0768|.0140|.9092|.0501|
|16|0|.25|max|.3853|.0499|.0437|.9064|.0883|
|16|0|.25|sum/unique|.3813|.1580|.1870|.6550|.3317|
|16|32|.25|max|.3733|.0476|.0458|.9066|.0922|
|16|32|.25|sum|.2784|.2228|.5789|.1983|.8091|
|16|32|.25|unique|.3821|.1548|.1909|.6543|.3404|
|64|0|0|max|.4534|.0374|.0240|.9386|.0478|
|64|0|0|sum/unique|.8257|.2729|.0029|.7242|.0544|
|64|32|0|max|.4507|.0395|.0212|.9393|.0453|
|64|32|0|sum|.3853|.2616|.3475|.3909|.5958|
|64|32|0|unique|.8196|.2757|.0031|.7212|.0525|
|64|128|0|max|.4450|.0365|.0221|.9414|.0440|
|64|128|0|sum|.2855|.2549|.6243|.1208|.8816|
|64|128|0|unique|.8223|.2736|.0036|.7228|.0522|
|64|0|.25|max|.4005|.0644|.0501|.8855|.1026|
|64|0|.25|sum/unique|.3968|.2634|.3396|.3970|.5917|
|64|32|.25|max|.4003|.0601|.0516|.8883|.1004|
|64|32|.25|sum|.3276|.2531|.4926|.2543|.7356|
|64|32|.25|unique|.3928|.2551|.3357|.4092|.5782|

Independent evidence aggregation improves forced-choice accuracy as the number of informative sources increases in this generator. Strict null calibration still yields high abstention, even with 64 independent sources. Exact duplicate source replication invariance assertion passed. Raw sums are dangerously sensitive to repeated evidence, and exact deduplication fails to handle distinct but correlated sources. For equal variance and equicorrelation rho, Var(sum)=N*(1+(N-1)*rho); effective independent source count N/(1+(N-1)*rho), about 3.82 at N=64, rho=.25. This mathematical example explains why counting activation paths as independent evidence is unsafe. Correlation alone does not establish source identity. Next test dependence-aware weighting and null calibration on independent held-out regimes, including uncertain provenance; do not use latent scores as verified facts. No real history, dictionary import, production change, API calls or ACE integration. Prior T1-T17 execution claims not independently reverified in this turn.

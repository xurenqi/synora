# TimlMemBench recall-preserving pairwise pilot — 2026-12-10
Reuse pinned official CC BY 4.0 train/dev subset (54 train / 540 candidate pairs / 51 positives / 7 explicit forbidden; 26 dev). No holdout read or tuning. Source commit 614aebe869e7387f5e04e0b5b057614d76f13029, blob fb31a82f7ea7be96d313dc8de38ddc783a351eab; both source hashes checked on Tencent host. Pairwise preference optimization: 453 pairs, equal question weights. Validation gate protects every baseline top1 hit and every baseline top3 gold item, plus nondecreasing MRR. Hard suppression disabled below predeclared 50 explicit forbidden training labels (heuristic minimum, not adequacy evidence).
Initial run ffa832f1-1369-4d97-b40e-0cc22cef8aad failed before fitting: wrong interpreter lacked numpy; source sync verified. Reused previous isolated research venv /tmp/synora-joint-accept.NInCdC/venv; successful task a1adbc0f-517c-415e-a9b7-d58895f6684a, exit 0, 14.85089s. Outputs in /home/ubuntu/synora-research/timl-public-train-ce53ad0/pairwise-614aebe/.
| Metric | R1 dev | selected dev |
|---|---:|---:|
| Top1 |21/23|21/23|
| Complete top3 |23/23|23/23|
| Gold recall at 3 |24/24|24/24|
| MRR |0.956522|0.956522|
| Forbidden top1 |1/7|1/7|
| Forbidden top3 |6/7|6/7|
| No-gold selected |3/3|3/3|
30 feasible configurations. Selector preferred alpha=0, beta=0, threshold=1.1: effectively R1; no gain. Correct recall constraint implemented and exercised on dev, not proof of generalization. Do not deploy or evaluate an equivalent R1 again on remaining holdout just to claim progress. Full train/dev expansion not performed. Next: expand official train/dev worlds, count explicit forbidden and relation/time/negation hard negatives, retain protected holdout and train-only fitting; use previously untested holdout only once a nonzero candidate has been selected on dev. No production changes, paid API, or persistent process.

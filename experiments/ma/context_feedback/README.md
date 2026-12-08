# MA context feedback pilot
2026-12-08. Synthetic reranking simulation only. Not production MA, not a model benchmark. No private chat or paid inference.

Run `python experiment.py`. 100 seeds; each condition uses 360 training and 180 evaluation queries per seed. 12 oracle context IDs, 4 candidates per group, 10% target omission. Feedback only for selected candidate: 20% perfect explicit feedback (+/-2), 50% simulated judge (+/-1, with stated error), 30% absent. Changed scenario changes target in four contexts halfway through training. Evaluation does not update state; evidence decay remains active. Random inputs matched across policies.

Prior Beta(2,2); weighted evidence p,n; decay half-life 100 turns for simulation (not a recommended production time constant); score multiplier 1+0.5*(p-n)/(4+p+n). Frequency comparator capped at 1.5; global comparator keys by memory; contextual keys by context and memory. Scores supplied synthetically, not actual A/G/P. Oracle context labels favor contextual method by design. No unseen-context evaluation, no no-answer/abstention, no delayed feedback, no real-world validity or causal proof. No automatic reward for mere projection in feedback arms. A separate frequency comparator deliberately rewards mere selection.

Observed top-1 rates in results.json (rounded independently from local results). Candidate coverage 89.994%; reranking cannot recover omitted targets. Context-aware feedback is a candidate for further test, not a release decision. Existing DSH reinforce/confirmUse separate from MA mode A; do not treat model answer completion as confirmed useful recall. Next: actual MA candidate replay, blind adjudication and independently labeled cue clusters, temporal split, delayed/noisy evidence, no-answer negatives, scope/lifecycle and cost tests. No production changes.

References: https://github.com/open-spaced-repetition/free-spaced-repetition-scheduler ; https://arxiv.org/abs/2209.01665 .

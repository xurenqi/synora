# T32 — Selective verification ranking on real Chinese inference data
2026-12-08. Independent research, not production ACE. Local environment rechecked: torch present, transformers/sentence_transformers/onnxruntime absent, checked model cache directories absent. Pretrained verifier still not executed. Instead evaluate error prioritization, a distinct question from T29 classifier accuracy.

OCNLI data/ocnli/dev.json revision 02d55cb3c7dc984682677b8dd81db6a1e4710720, blob 562b7c18c7ec7cdca0650df37bcd88e07bb2ee2b. Initial root path returned 404; repository tree inspection resolved actual path. CC BY-NC 2.0 research only, no dataset or weights redistributed. Same exact premise-group split as T29, 1782 train/604 calibration/564 test. Same hashed character features and SGD pair/hypothesis-only predictors regenerated to produce necessary scores, not a new independent test set; pair anchor 295 correct, 269 wrong. Logistic error ranker trained on 604 calibration error labels with fixed 200 batch steps and L2 .01, features: confidence, entropy, total variation between pair and hypothesis scores, argmax disagreement, overlap, length ratio, both score vectors. No test labels in fit. Test ranked at fixed count budgets 56/141/282. Tie by original index. Random column is analytical expectation, not sampled run. Errors captured are known retrospective errors selected for review, not corrected errors. Remaining error rate excludes selected cases; no downstream verifier, actual correction rate or latency/cost measured.

| Method | 56 reviews | 141 reviews | 282 reviews |
|---|---:|---:|---:|
| Random expected errors |26.71|67.25|134.50|
| Low max score |37|90|161|
| Small top-two gap |37|95|162|
| Entropy |37|84|159|
| Pair/hypothesis score disagreement |23|57|128|
| Learned ranker |38|83|163|

At 25% budget margin captures 95/269 errors (35.32%); 46/141 reviews were originally correct; remaining 174/423 error rate 41.13%, baseline 47.70%. Learned is slightly better at 10% and 50% budgets, not a universal margin advantage. No intervals or significance claim; same weak classifiers sharing features/training data, disagreement failure is specific to these predictors. Ranking fixed budgets across full test batch, not a validated online policy or calibrated error probability. OCNLI internal dev split has been reused; no independent external test or conversational decision benchmark. Actual JS isolate 2557ms for training and evaluation excluding retrieval; no inference-only cost claim. Source readback blob bb418e2ee8c524f71bf5ecb1b2f2e035a81fc26b, 4346 chars; standalone Node CLI not separately run. Premise-disjoint and T29 anchor assertions passed. Reproduce: node selective_review_t32.mjs /path/to/dev.json.

Next: retain margin as inexpensive review ranking baseline, compare against actual pretrained verifier and measured review benefit (including initially correct answers made wrong), rather than adding more weak-model variants. Keep review priority distinct from recall value and truth, ACE remains final decision authority. No production, ACE, user data, Codex branch or inference API changes.

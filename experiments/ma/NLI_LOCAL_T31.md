# T31 — Offline NLI adapter and Chinese semantic stress cases
2026-12-08. Independent research, no production or ACE changes.

Environment checked: torch available; transformers, sentence_transformers, onnxruntime, tokenizers absent; checked Hugging Face cache and /opt/models absent. Prior DNS blocker remains unresolved, no new download attempted and no pretrained model run. No API calls.

nli_local_t31.py: local CPU-only model directory, safetensors required, no remote code or automatic downloads; explicit documented label mapping required if config ambiguous, named scores, stable softmax, no silent truncation, per-file SHA256 manifest aggregate, runtime metadata. Requires a dedicated regular-file model directory; does not accept symlinked snapshot trees. Manifest is a fingerprint of local files, not independent provenance verification; use a trusted frozen revision. Explicit label order must be verified against model documentation. No installed Transformers, so real model-loading path untested. Actual Python execution of --selftest passed 14 assertions, synthetic logits with real torch CPU, not actual pretrained inference. Uploaded source Git blob 201bec4a7c20a9f1c6643b09a404911458667b7b matches independently calculated local Git blob (6831 bytes). Tests cover pair schema, duplicate/gold fields, label order, nonfinite logits, stable scores, batching, length limit, missing weights and manifest change.

nli_challenge_t31.mjs: new authored 24 Chinese sentence pairs, 8 each entailment/neutral/contradiction, four groups of six (negation, time/correction, quotation, scope/conditional). Exports ID/premise/hypothesis only; labels remain visible in source, so not blind. Separate score accepts T30 schema and complete finite normalized scores, thresholds 0/.4/.6/.8, ties abstain; neutral is not abstention. Same author, deliberately adversarial for earlier premise-only polarity rule, no independent annotation or model evaluation. JS isolate actual selftest 2ms, count/balance, permutation and missing predictions checks passed. Source readback blob 4e69a0d9b14af0aede44f4eb3b6e6e58bdc65d86, 5273 characters; Node entry not separately executed. Frozen T28 premise-only rule (not designed as NLI) yields 8/24 correct, 15 wrong definite, 24 accepted; group accuracy 2/6,1/6,3/6,2/6. Negative result is targeted challenge, not real user performance. No new semantic-model scores.

Reproduce from experiments/ma (Python with torch for selftest, compatible installed transformers and safetensors for actual inference):
```sh
python nli_local_t31.py --selftest
node nli_challenge_t31.mjs selftest
node nli_challenge_t31.mjs export > challenge.json
node nli_contract_t30.mjs export decision_scope_t28.mjs > pairs.json
python nli_local_t31.py --model-dir /path/to/local-model --model-id MODEL_ID --input pairs.json > predictions.json
node nli_contract_t30.mjs score decision_scope_t28.mjs predictions.json
python nli_local_t31.py --model-dir /path/to/local-model --model-id MODEL_ID --input challenge.json > challenge_predictions.json
node nli_challenge_t31.mjs score challenge_predictions.json
```
Supply --labels only if required and verified against model documentation; do not guess. Model loading/inference performance and correctness still need real local model execution. The next stage is actual pretrained NLI evaluation, not further rule tuning. No production, ACE, private history or Codex branch edits; no T1–T30 rerun.

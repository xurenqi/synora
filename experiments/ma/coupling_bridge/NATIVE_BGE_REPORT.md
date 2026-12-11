# Native BGE/MA integration evaluation

Fixed integration commit d8c71d08637df12b7867a317de20c4bf10e82471, incorporating the frozen concept-label closeout b4074e8acffdb7d67c17d741770c79b0ff131b69 as second parent. [CI 48845054270](https://github.com/xurenqi/synora/actions/runs/48845054270), job 150195043387 completed successfully. Existing public BGE-small-zh-v1.5 CPU model and tokenizer loaded via the existing serving class, which enforces the calibrated SHA256 hashes. Actual MA-B/P/A/G packets, native R1/R3 weights, BM25 and ma_unified.propose/secondary_proposal used; projected MA packets supplied through a scoped mock at the bridge boundary, not by changing ranker parameters. Baseline projected packet and unchanged serving proposal agree on all 17 candidate lists. Actual BGE seed-to-seed cosine provided to both diffusion comparators. 217 texts encoded by the shared encoder. No LLM API, real chat history, or production writes. Both the native CI and parallel native packet export CI 48845053979 passed.

The frozen 50 synthetic messages and 17 previously evaluated queries are reused for an integration comparison, not a new blinded test. The 11 positive queries include eight deep associations and three exact structure queries; six have no gold target. Primary proposal holds up to three references; alternatives append up to two novel tentative references. Native secondary can return fewer. All lanes are evaluated even when the real router would not request secondary recall. No generation or final evidence consumption is simulated.

The same label lifecycle closeout re-passed: 18/18 strong wrong structural fragments -> 0/18 above the diagnostic 0.25 candidate threshold; this is not a retrieval accuracy guarantee. To preserve the new raw confidence penalty, the existing family-capped pre-penalty sum supplies the normalization denominator. Two local arithmetic checks passed: all same-family weights reduced to 20% retain a 0.2 total rather than being reset to 1; a mixed two-family query retains a total 0.6. The unmatched-IP example in the integrated data has total 0.6. No extra IDF multiplier or new threshold.

| Candidate list | Gold hits /11 | Deep hits /8 | Top1 /11 | Extra non-target candidates on 6 negatives vs tagged primary |
| --- | ---: | ---: | ---: | ---: |
| Existing native primary | 3 | 0 | 2 | 0 |
| Label native primary | 3 | 0 | 2 | 0 |
| Label primary + existing secondary | 3 | 0 | 2 | 0 |
| Label primary + sparse diffusion | 4 | 1 | 2 | 10 |
| Label primary + coupled M2 | 4 | 1 | 2 | 10 |
| Label primary + shared-family filtered sparse | 4 | 1 | 2 | 6 |
| Label primary + shared-family filtered M2 | 4 | 1 | 2 | 6 |

All six no-target queries still have tentative primary candidates, but both original and tagged native calibration gates reject all six. This is not evidence of final refusal or answer correctness. Coupled and non-coupled channels recover exactly the same hiking/map reference (case 7); none of the other seven deep targets is recovered with the two extra references. Traversed edges: sparse 11640, M2 15718 (+35.03%); resonance events 1076. The difference is graph work, not an end-to-end speed estimate.

Native fusion can mask label-only gains: in this suite all three exact targets were present in the original and tagged candidate lists; the correct IP stays second behind the reversed IP. Thus label-only top1 improvements from prior experiments must not be described as a native ranking improvement. Need a narrowly scoped serving exact-label regression/acceptance check before release. Preserve label candidate and original evidence paths; M2 is not justified as default. Multi-source sparse may be a future optional tentative supplementary channel, not a replacement of calibrated primary or proven production improvement. No parameter retuning on this reused set.

Local original sandbox ZIP SHA256 5243c5216c9cdeddcf2e3e4c760953ab7d9fa07b1ab65fc11a459f75f5171ae6 verified; original source retained locally. Synthetic CI artifact 16554329735, 29480 bytes; extracted native_bge.json SHA256 92f1b5b3f047b00b215d97a2d413f10a2168144b6b51a2f5e55295112d2f962f. Local evaluator Git blob 862db364d4603394ba0e075750fd1e733d212c9b. Reproduce locally with the user-supplied original sandbox on PYTHONPATH, using evaluate_native.py and the synthetic CI artifact. No production deployment in this experiment.

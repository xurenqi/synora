# MA T23 — signed signal competition
2026-12-08. Isolated synthetic study, not a natural-language or COW benchmark.

Actual JS isolate execution 17,941 ms, source readback blob b422c8e0ab07083fd33be831eca6cec70402429b, 3488 characters. Node entry not separately executed. Twenty seeded streams x 1000 event pools = 20,000 pools. Each has 32 unique four-role events, 12 possible values per role, a target and distractor constructed to share two positive cues and differ on two other roles. 45% of queries get a third positive cue. Five conditions share pools (100,000 condition instances, not 100,000 independent pools). Roles, query polarity and scopes supplied explicitly, not inferred. Score = positive exact role matches; global (individual role-value suppression) subtracts .75 per negative role-value hit, scoped subtracts 1.5 only if all negative pairs match, hard excludes the same full conjunction. All use common score >=2 and lead >=.5, no calibration. Global does not suppress across roles in this experiment. No persistent writes from retrieval.

| Condition | Positive | Individual suppression | Scoped soft | Scoped hard |
|---|---:|---:|---:|---:|
| Clean contrast correct | 8852 | 7504 | 17971 | 17971 |
| Irrelevant negative correct | 8852 | 10470 | 8925 | 8925 |
| Partial negative correct | 8852 | 7365 | 0 | 0 |
| Corrupt scope correct | 8852 | 0 | 0 | 0 |
| Corrupt scope wrong | 0 | 1385 | 14453 | 14453 |
| Absent intended target false accepts | 19708 | 0 | 13638 | 13638 |

Denominator 20,000 per row. For clean and irrelevant all other positive outcomes abstain. Partial condition scoped/hard wrong 1393, abstain 18607; individual wrong 0. Corrupt condition scoped/hard abstain 5547, individual 18615. Absent condition has an event matching all positive cues but excluded by negative conjunction, so no intended admissible target; partial-match distractors remain and may be accepted. This is an intentionally conservative label, not literal empty history. Individual suppression has zero false accepts here due to chosen construction and threshold, not calibrated general superiority. Partial/corrupt scopes intentionally exclude part/all of the intended target to model upstream mistakes; they are adversarial mechanism stress tests, not measured parser error distributions. Scoped soft and hard coincide under these particular score/threshold settings, no claim of soft advantage. Empty negative, query nonmutation, permutation and metric conservation assertions passed.

Conclusion: scoped suppression can resolve designed distractor conflicts, but hard/sufficiently strong soft suppression is fragile when scope is misidentified; exclusion of one candidate does not establish another. Next evaluate uncertain scope and joint positive support, separate candidate suppression from authority to select another candidate, preserve read-only candidate evidence, use independent feedback for reliability, compare under equal false acceptance constraints. No production, ACE, personal data, API or earlier code modifications. Prior T1–T22 not rerun. No language parser, learned network, real data, or actual ACE improvement demonstrated.

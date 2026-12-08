# MA T24 — learned trust of suppression and positive evidence separation
2026-12-08. Isolated synthetic experiment. No production, ACE, personal data, or inference API changes.

Actual JS isolate execution 9369 ms. Source readback blob 3aed39dfd27ecaf1c27973bd78909b6060ba68a0, 4176 characters. Node entry not independently executed. 20 seeds x 3 phases x 1200 tasks = 72,000 underlying generated tasks, shared across feedback proportions 0, .1, .5. 16 candidates, four roles, 16 values. Three positive role-value cues; one distractor shares all three in ~half positive tasks, otherwise two. ~25% absent intended target (decoy has all three positive cues but true exclusion). Source reliability .95/.75/.35, reversed in phase 2, restored phase 3. Source produces a two-role negative conjunction, validity and independent random feedback supplied by simulator. Trust requires >=8 independently verified observations and Beta(1,1) posterior mean >=.8, cumulative or last 32 per source; not a credible interval or calibrated real confidence. Decision occurs before feedback. No changes without independent feedback, bounded window, prediction read-only, conservation assertions passed.

Methods: positive-only accepts unique full positive match; hard_partial excludes negative match then allows >=2 positive matches; hard_full requires all 3 positive matches after exclusion; veto_only refuses any conflict with unique full candidate and refuses all ties; learned methods share veto, resolve ties only for trusted source with a unique full-match survivor. Oracle knows whether proposed scope is valid, ignores invalid suppression, but does not know absent-target label, so cannot be interpreted as ideal overall decision. Fixed heuristic thresholds, not matched-error calibration.

Phase 2 (reversal), 10% feedback:
| Method | Correct % of positive | Wrong % of positive | Absent accepted % |
|---|---:|---:|---:|
| positive |50.01|0|99.61|
| hard_partial |69.02|28.74|90.22|
| hard_full |69.02|15.45|32.27|
| veto_only |34.71|0|32.00|
| cumulative |38.52|4.13|32.02|
| window |43.67|2.71|32.05|
| oracle |84.33|0|32.27|

Window exact phase 2 counts 7875 correct /489 wrong /9667 abstain (18031 positive), 1913 absent accepted /4056 rejected. Phase 2 correct/wrong (%) cumulative vs window: no feedback both 34.71/0; 10% 38.52/4.13 vs 43.67/2.71; 50% 37.31/3.65 vs 51.15/1.82. With zero feedback both exactly equal veto-only. Phase 3 with 10% feedback cumulative 37.00/0.75 vs window 44.08/3.08, so window not uniformly better. Unobserved wrong scope can conceal an absent intended target even with full positive evidence; source trust does not establish candidate existence. Oracle's ~32% absent accepts illustrate this specific construction and information boundary, not general impossibility. No claims of natural language accuracy or learned MA graph effectiveness. Scope labels and source reliability feedback are synthetic and unusually informative. Next distinguish unknown/contradiction/absence, compare independent positive existence evidence, selective feedback, and abstention cost; stop stacking synthetic thresholds and proceed toward unified realistic benchmark when available. No T1–T23 rerun.

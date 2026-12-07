# T14 — Optional value-of-information exploration

2026-12-08. Independent MA research, no production or API calls. Run: python experiments/ma/value_probe.py (NumPy 2.3.5 used in actual isolated execution). Executed source Git blob SHA-1 24e7530ab20390bed98c7c103f3209fb2bdda817. This round does not independently reproduce T1–T13.

A posterior over three Bernoulli evidence-reliability hypotheses (0.1, 0.5, 0.9) relaxes toward uniform each turn with hazard h. Actual observations with independently verified targets update the posterior. For a balanced binary task, expected decision utility above a direct guess is max(0, abs(E[p]-0.5)-0.12). One-step EVSI is the probability-weighted utility after a verified success/failure minus current utility. The probe score multiplies EVSI by the estimated feedback probability, estimated cue frequency and a discounted 80-turn future-use horizon, then subtracts the probe cost of 0.12. At most one extra probe per 20 turns, and none if score is nonpositive. This is an approximate finite-horizon value heuristic, not a proof of optimal exploration. Posterior reset, horizon, grid, prior and costs were chosen for this toy model. The ability to probe any cue is a simulator affordance. No oracle feedback is assumed in production.

Each condition uses 20 independent simulated paths of 4 x 1200 task turns, i.e. 96,000 task observations, generated as independent random draws from a single seeded NumPy generator. Policies share draws; conditions and hazard sensitivity reuse seeds. Do not sum them as independent observations. Recent = 32 verified observations with the T13-style uncertainty gate, no extra probes. None = same Bayesian reliability model as random/value with no extra probes. Random = fixed 5% extra probes. Value = optional positive-value probes. Recent is a new comparator on these draws, not a reproduction of T13. The discrete reliability model matches the first five simulated conditions; offgrid explicitly violates that assumption. No feedback means no new independent verification during test (initial verified training examples exist). Cost and accuracy units are synthetic, not actual tokens or monetary values.

## Actual results (mean net utility, hazard .002)

| Condition | Recent | None | Random | Value | Value extra probe rate |
|---|---:|---:|---:|---:|---:|
| Changing 25% feedback | .59632 | .54656 | .61069 | .63287 | .03027 |
| Changing 5% | .57694 | .54841 | .56837 | .55040 | .00577 |
| No feedback | .56088 | .52585 | .51985 | .52552 | .00272 |
| Stable | .70454 | .56490 | .65884 | .68320 | .02470 |
| Selective feedback | .57332 | .54761 | .58523 | .58473 | .01787 |
| Off-grid | .53463 | .50657 | .52795 | .52811 | .04064 |

Value beats its own no-probe baseline in all except no-feedback, but only beats the recent comparator in changing 25% and selective-feedback conditions. It does not consistently beat random. In changing 25% feedback, value accuracy .70339, ordinary evidence request rate .55733, extra probe rate .03027. Random accuracy .67427, ordinary request .47986, extra .05. Value's reduced *extra probe* count is not reduced total requests. Stable value allocates 1020/2371 extra probes to the useless .5 cue; not a solved curiosity trap.

## Post hoc sensitivity (not a held-out optimization)

| Hazard | Condition | Recent | None | Random | Value | Value extra rate |
|---|---|---:|---:|---:|---:|---:|
| 0 | Changing | .59632 | .58331 | .57749 | .58329 | .00024 |
| 0 | Stable | .70454 | .70909 | .70309 | .70909 | 0 |
| 0 | Sparse | .57694 | .55625 | .55328 | .55625 | 0 |
| .0002 | Changing | .59632 | .59319 | .61783 | .61509 | .00515 |
| .0002 | Stable | .70454 | .68522 | .69976 | .70168 | .00156 |
| .0002 | Sparse | .57694 | .58805 | .59587 | .59042 | .00465 |

All assertions passed in actual Python: zero/positive EVSI constructed cases, maximum probe budget, no-feedback policy equivalence for normal decisions and accounting of extra cost. HAZARD sensitivity uses same data, not an independent evaluation. Tie breaks by array index in toy simulator. No statistical significance claim.

## Decision

Do not deploy the exploration policy. Automatic belief relaxation can create self-induced uncertainty and needless evidence demand even in a stable environment. Lower hazard can help but an independently calibrated drift model is still missing; selecting .0002 after seeing results would be tuning on test data. Important next direction: distinguish observed contradiction from absent evidence; learn or infer change dynamics with multiple time scales, test stable and changing cues plus scarce feedback against simple baselines, then revisit probe scheduling. Preserve raw history. MA provides predictive signals; ACE remains the single controller. No user data, no model calls, no changes outside experiments/ma.

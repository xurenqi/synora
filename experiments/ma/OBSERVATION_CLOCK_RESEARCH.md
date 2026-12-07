# T15 — Observation-clock learning and multi-rate model selection

Independent toy reliability experiment, not an MA activation network or production ACE implementation. Actual Python execution in this turn, 3.888 s for the complete experiment in the local test environment; executed source Git blob SHA-1 76f1775cebd3fe824ef4e198727a0fe9c358cefe. Normalization and no-feedback invariance assertions passed. Earlier T1–T14 execution claims are not independently verified by this run.

Run: python experiments/ma/observation_clock.py (NumPy).

## Protocol

24 paths, four phases of 800 turns, 76,800 task rows per condition; six conditions share a seeded generator and paired policies. No extra probes. Binary balanced targets, four externally supplied cue IDs, independent simulated evidence, and randomly missing feedback (cue-dependent in selective condition). Each cue begins with 32 verified examples. All policies use the same point-estimate gate abs(mean reliability-.5)>.12, with cost .12 per acquired evidence. This differs from the uncertainty-penalized recent-window gate in T14, and is not a T14 reproduction. Oracle sees hidden reliability. Learners see independent outcomes only for acquired and verified evidence.

Posterior over 19 reliability values .05 to .95. Time baseline relaxes by .002 each turn. Observation-clock alternatives relax only when new verified evidence arrives: slow .005, fast .08 per verified observation. Ensemble mixes four hazard models [0,.005,.08,.25]; updates model weights with observed predictive likelihood and 2% uniform mixing per verified observation. Recent retains 32 verified observations; frozen never updates. The ensemble is a heuristic mixture, not an inferred true environmental hazard. All parameters selected for this exploratory test, not independently optimized.

## Executed results

Mean net utility (synthetic accuracy minus evidence costs):

| Condition | Recent | Frozen | Time | Slow | Fast | Ensemble | Oracle |
|---|---:|---:|---:|---:|---:|---:|---:|
| Changing 25% | .59511 | .55439 | .56638 | .58894 | .54898 | .56707 | .67345 |
| Changing 5% | .55431 | .55439 | .55764 | .58350 | .57113 | .57840 | .67345 |
| Zero feedback | .55439 | .55439 | .53871 | .55439 | .55439 | .55439 | .67345 |
| Stable | .70765 | .70319 | .60158 | .67726 | .55604 | .61876 | .70784 |
| Selective feedback | .55502 | .55439 | .56682 | .57391 | .55226 | .56458 | .67345 |
| Off-grid | .56389 | .53273 | .52088 | .55419 | .51162 | .52598 | .60240 |

Ensemble minus recent paired mean/SD by condition: -.02803/.02498, .02409/.02725, 0/0, -.08889/.03376, .00957/.02792, -.03791/.02147. No significance claim. Stable ensemble accuracy .66951, evidence acquisition .42286, versus recent .79768/.75026. Zero-feedback ensemble posterior arrays and mixture weights unchanged; outputs exactly equal frozen. This proves the tested implementation does not age beliefs without verified evidence, not that keeping old beliefs is always correct.

## Decision and counterexample

Slow observation-clock updating is useful in two scarce-feedback conditions but does not consistently beat recent-window learning. Ensemble fails the stability criterion. Observation-clock learning retains a selective-observation trap: if the gate declines a cue, neither evidence nor feedback is obtained, so that cue's posterior remains unchanged and it cannot become eligible again without another independent information source. This is an absorbing state under the toy policy. Separating belief from evidence freshness helps conceptually, but the current implementation cannot infer change during unobserved intervals. Next: separate observation of environmental changes from costly retrieval, use independently justified feedback, and test a concrete episode network instead of endlessly tuning synthetic decision policies. Preserve original history. No real data, model API calls, production changes, or integration into ACE.

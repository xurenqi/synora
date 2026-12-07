# T12 — Reversible calibration under selective feedback

## Evidence and scope
T11 source blob bcb9787dbce5a914b3bb686623915bd79d6e5183 was independently reproduced in a Python environment this turn; source SHA-1 checked using Git blob framing. All printed T11 metrics match its report, including the reliability-reversal failure and read-only assertion. This does not independently verify T1–T10.

T12 executed Python source blob 7f01af5eeacd801a1e0b25a25f95c8813bb53fff. Run: python experiments/ma/reversible_calibration.py. Assertions for read-only estimates, exclusion of unverified or unobserved feedback, reversible estimates, bounded recent evidence, and cue isolation passed.

The simulated binary outcomes are balanced and four cue IDs are provided. Initial 100 independently verified evidence observations per cue. Four sequential phases of 2,000 examples per seed, 20 seeds (160,000 distinct evaluation rows; same rows reused in feedback conditions and policy comparisons). No real language, MA activation network, production or API calls. Reliability for cue 0 changes .9 -> .5 -> .1 -> .9; cue 3 changes .9 -> .1 -> .5 -> .9. Other cues are stable controls. Cost .12 per requested observation. Selection precedes observation. Verified outcomes arrive randomly at nominal rates 25%, 5%, or 0%; evidence reliability can only be updated when evidence was acquired AND independent target feedback is available. All outcomes are known to evaluator only. The oracle knows the simulator's current reliability and is not a deployable policy.

## Decision
With s successes among n verified observations, posterior mean p=(s+1)/(n+2), posterior SD sqrt(p(1-p)/(n+3)). Request evidence when abs(p-.5)-SD > cost; choose its direction by p relative to .5. The one-SD penalty is a heuristic, not a calibrated confidence guarantee. Recent window retains 32 verified observations per cue; the optional probe policy acquires evidence with independent 10% probability even if the gate would decline. Window and probe settings were chosen for this experiment, not optimized on independent validation. No production exploration is proposed or authorized.

## Executed results
Means across the same 20 seeds. Columns: accuracy, request fraction, net utility.
| Feedback | Frozen | Cumulative | Recent | Recent + probe | Direct | Oracle |
|---|---|---|---|---|---|---|
|25%|.6511/.7512/.5609|.6149/.5291/.5514|.6342/.3522/.5920|.6492/.4561/.5944|.4981/0/.4981|.7514/.6258/.6763|
|5%|.6511/.7512/.5609|.6497/.7458/.5602|.6434/.4324/.5915|.6453/.4891/.5866|.4981/0/.4981|.7514/.6258/.6763|
|0%|.6511/.7512/.5609|.6511/.7512/.5609|.6511/.7512/.5609|.6515/.7761/.5584|.4981/0/.4981|.7514/.6258/.6763|

At 25% feedback, phase-by-phase utility:
Frozen .7084/.4115/.4093/.7144
Cumulative .7084/.4294/.4979/.5698
Recent .7006/.5482/.5599/.5592
Recent+probe .7017/.5465/.5671/.5625
Direct .4968/.4989/.4992/.4977
Oracle .7084/.6404/.6420/.7144
Across-seed SD of overall utility: recent .0229; recent+probe .0070. No significance claim for their small average difference.

## Conclusions and limits
Recent verified evidence improves simulated adaptation over cumulative counts here, but recovery is incomplete and the oracle gap is large. Random probing is not consistently beneficial: at 5% feedback it lowers utility, and without feedback it only incurs extra cost on average. This is a selective-feedback trap: declining evidence can prevent observing its future usefulness. An unverified response must not substitute for outcome feedback. These results isolate one evidence channel, not an ACE controller integrated with MA. Balanced targets and randomly missing labels are strong simulator assumptions; real labels can be selectively missing or contaminated. A 32-observation window is not a general forgetting rule, and persistent counts here retain redundant observation bits. Next: targeted, budgeted exploration in sandbox and explicit uncertainty about missing feedback; distinguish true drift from sparse feedback before integrating any validated MA signal into ACE. Preserve all original history; no production edits or model calls.

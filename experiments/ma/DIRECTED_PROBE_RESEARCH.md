# T13 — Directed exploration under equal probe budgets

Actual isolated Python execution in this turn, Git blob SHA-1 (including Git framing) 68d6f477aa19b784c647f91cf50a73d02ff11762. Run: python experiments/ma/directed_probe.py. Equal-budget and zero-feedback invariance assertions passed. Execution about 10.14 seconds in the experiment environment, not a production benchmark.

## Hypothesis and protocol

Can stale verification or uncertainty near the action boundary select more valuable evidence channels than uniform random exploration? Separate sandbox probes can select any of four cue channels, independently sampled; this is an additional simulator affordance, not an existing MA capability. Four phases of 1200 turns, 20 paired seeds (96,000 task rows per condition); five conditions reuse random seeds and share many underlying draws, not 480,000 independent observations. Each probe strategy receives exactly 240 extra probes per seed (5% of turns) and pays .12 per probe in addition to the cost of evidence used for normal decisions. No-probe recent-window baseline, random, stalest, uncertainty-and-age directed, oracle. Window of 32 verified samples and T12-style decision gate. Only independently verified acquired evidence is learned. Oracle knows hidden reliability. No LLM, real history or production access.

Directed priority: effective uncertainty sqrt(posterior_SD^2 + .25*(1-exp(-age/250))); distance to evidence-use boundary = abs(abs(p-.5)-.12); priority = uncertainty * exp(-.5*(distance/uncertainty)^2) + .10*(1-exp(-age/250)). Heuristic, not a calibrated expected value of information. Argmax tie breaks by index in the simulator (particularly pathological with no feedback); not appropriate for production. Stable cue 2 is uninformative (.5). Selective verification gives changing cues 0 and 3 one fifth of nominal probability and other cues nominal probability. Probe budget and priority parameters chosen before these runs, not validated on independent natural-language data.

## Results

Mean net utility, including probe cost:
| Condition | None | Random | Stale | Directed | Oracle |
|---|---:|---:|---:|---:|---:|
| changing, 25% feedback | .6023 | .5964 | .5963 | .5964 | .6782 |
| changing, 5% | .5757 | .5717 | .5700 | .5696 | .6782 |
| changing, 0% | .5619 | .5559 | .5559 | .5559 | .6782 |
| stable, 25% | .7117 | .7064 | .7063 | .7055 | .7124 |
| changing, selective 25% nominal | .5757 | .5720 | .5706 | .5702 | .6782 |

At 25% changing, directed minus random mean .00004, paired across-seed SD .00063; at 5%, -.00210, SD .00472; stable -.00085, SD .00304; selective -.00184, SD .00447. No significance claim. At stable 25%, directed spent 4662/4800 probes (97.125%) on permanently uninformative cue 2; changing 25%: 2454/4800 (51.125%) on cue 2. With zero feedback all extra policies have exactly .006 lower net utility than no-probe baseline by design.

## Interpretation and next step

The tested curiosity heuristics fail to beat no additional probing in all five conditions. Do not add a curiosity module based on this result. Low confidence/staleness alone is not expected learning value. Probe allocation has a persistent low-value-channel trap; no independent feedback means no calibration. More effective exploration would need to estimate probability of obtainable independent feedback, future use frequency and potential downstream decision improvement relative to cost, allow no probe, and explicitly test whether observations can be obtained in the real architecture. A cue with no value now may change later; absence of evidence does not prove permanent irrelevance. The experiment does not establish that all directed exploration is useless. No claims about language performance, production ACE, actual MA network, or neuroscience. No deployment or changes outside experiments/ma.

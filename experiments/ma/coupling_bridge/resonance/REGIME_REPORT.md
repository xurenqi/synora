# M2 activation quantity, inhibition and convergence regime exploration
2026-12-12. Independent research, not production rollout. Baseline original sandbox algorithms.py SHA256 4e5e61b8611f2ebb49be5d1cb392c5463f9ed480992a06868a348e3c74bb65b1. Existing synthetic native_bge.json SHA256 92f1b5b3f047b00b215d97a2d413f10a2168144b6b51a2f5e55295112d2f962f (CI 48845054270 artifact 16554329735). Run the three scripts locally with the original supplied sandbox and parent coupling_bridge on PYTHONPATH. Original M2 code is not uploaded. No private history, paid model or production changes. Parameters exploratory, not selected for deployment.

## Reproduced prior 17-query native packet experiment
Each lane appends up to 2 novel candidates to the same native primary list. Same BGE seed cosine for both, same original family cap and preserved structural attenuation. Columns: total hit/11 positive queries (sparse, M2), edge traversals (sparse, M2).
| scale | beta | theta | hits | traversals |
| --- | --- | --- | --- | --- |
| .5 | .03 | .0015 | 4,4 | 6761,8251 |
| 1 | .03 | .0015 | 4,4 | 11640,15718 |
| 2 | .03 | .0015 | 4,5 | 17145,26553 |
| 4 | .03 | .0015 | 4,6 | 23427,34773 |
| 1 | 0 | .0015 | 4,4 | 11786,16317 |
| 1 | .03 | .00075 | 4,5 | 17558,27185 |
| 1 | .03 | .000375 | 4,6 | 24347,36425 |
| 1 | .03 | 0 | 4,8 | 191722,191722 |
All conditions append 10 extra wrong references across the six no-target cases. The zero-threshold case visits 12.2x as many edges as frozen M2. Old data is a regression, not independent validation. Scale and theta are not fully independent: with theta_r=2*theta above its floor, scaling initial mass and theta by c and beta by 1/c preserves the trajectory up to scale. Need separate number of independent families from energy.

## New controlled graphs
120 constructed graphs (30 single-route+unrelated seed, 30 genuine convergence, 30 true convergence+generic hub trap, 30 no target+generic hub); edge counts are generated real-valued synthetic weights using the MA-style 0.7*w/(sum+2) effective rule, not native dialogue graphs. Equal IDF, 12 steps, delta .5, eta .38. At theta=.000375, total seed energy=1, sparse vs M2 in clean convergence: top3 5/30 vs 26/30, edge traversals 6725 vs 6888 (+2.4%). Hub-trap true targets both 0/30, generic hub top1 0/30 vs 23/30; negative generic hub top1 0/30 vs 22/30. All negatives nonempty. Beta .3 reduces negative hub top1 to 18/30 but reduces clean top3 to 18/30, doesn't rescue trapped true targets.

Paired count test: 30 fixed eight-branch graphs per topology; choose first 1,2,4,8 sources on SAME graph. Fixed total energy 1, theta .000375. Clean true-target top3 sparse/M2 at k=1:24/24; k=2:6/29; k=4:0/20; k=8:0/30 (all counts /30). M2 top1 at k=1,2,4,8:0,0,12,30; sparse 0 throughout. At k=8 edges 14780 vs 15028 (+1.68%). With generic hub trap M2 true top3 at k=2,4,8 all 0; generic hub first 20,30,30 of 30. Fixed per-source energy .5 tested separately (see script). Topology engineered to test mechanism, not blind semantic recall. More genuinely convergent inputs improve resonance only in this topology, not a guarantee for natural language. Source count and graph size held separate in paired test; graph has unqueried branch nodes throughout.

## Why global inhibition is not enough
For k balanced, independent sources at one node and no semantic redundancy, R/a=sqrt(1-1/k). Existing retention before competition/soft-threshold is 0.5+0.65*(R/a)*R/(theta_r+R). At high activation it approaches 0.5, .9596, 1.0629, 1.1080 at k=1,2,4,8. With effective outgoing sum <=.7, total local retention+outflow upper bound .766,1.2256,1.3289,1.3740 respectively. These are bounds not measured divergence. For k>=4 a balanced strong junction can have retention alone >1; beta controls total amplitude but cannot know which junction is relevant. This can amplify both true and accidental convergence. Finite horizon, beta and thresholds remain necessary.

Local inhibition experiment: only multiply resonance term by outgoing concentration H^alpha, H=sum((w/sum w)^2), alpha=.5 or 1. Original algorithm loaded locally, only this expression patched in memory; 180 zero-exponent comparisons verified exact score lists and edge counts against original. 30 fresh controlled graphs per case. At k=4 and theta=.000375, clean top3 M2 20/30 ->13/30 ->9/30; generic-hub false top1 in trap 29/30 ->23/30 ->16/30; true trapped target stays 0. Reversal control (broad true junction, narrow false junction) all variants generic hub top1 30/30. Reject simple degree/concentration-only suppression as sufficient. The issue is semantic/contextual relevance of converging independent evidence, not merely the number of edges. More inhibition is not automatically better.

Next: test natural two-independent-topic queries with a documented shared relation, contrasted against a common-but-irrelevant meeting node, single causal chain and independent-topic coexistence. Keep seed scale and number separate, use same work budget and freeze parameters before holdout. Consider only evidence-conditioned local gain/inhibition if it adds value. No production change.

# First native label + M2 joint regression

Fixed integration commit: cf19131b35a8e3ef40f6ea35a12d7b39bed7eaeb. Original label input: e83a68f0e603fe3bd1fe36cf3211503b0a2d0298. Previous coupling bridge: f45db2aae7d260ede2f86417d0c9cf483adfbf84. Typed node IDs now preserved instead of flattened to display values, including separate mentioned-date and message-date nodes.

- Original user-supplied M2 sandbox (ZIP SHA256 5243c5216c9cdeddcf2e3e4c760953ab7d9fa07b1ab65fc11a459f75f5171ae6), unchanged; not uploaded to GitHub.
- Local Python bridge tests: 15/15 passed. Separate synthetic cycle smoke: one family => zero resonance and exact gamma=0 score parity; adding independent source => positive resonance and a stronger three-hop target score.
- Actual native MA + mixed lexical + labels + BM25 export: [CI 48841603348](https://github.com/xurenqi/synora/actions/runs/48841603348), job 150182771297 success, artifact 16554082082 (9078 bytes). Local evaluator blob 62b73b0ab7e7d409e5fa434c7f157c21a4b45f05 matches committed file. Downloaded synthetic artifact, executed original M2 locally. No production access or paid model calls.
- 23 synthetic messages, 4 sessions, 16 **previously seen** label queries (12 positive, 4 no-target), nodes 64→81, expanded edges 456. Known node mapping asserted against exported actual graph. No BGE similarities provided.
- Native MA-B, MA-P, and existing BM25 scores were independently ranked and combined with diagnostic equal-weight RRF (k=60, each channel top 10). This is NOT the existing production fusion. M2 uses original frozen parameters and sum1 family-capped seeds. M2 scores exclude seed nodes: standalone channel metrics are diagnostic only.

| Diagnostic rank | Top1 / 12 | R@5 / 12 | MRR@10 | No-target nonempty / 4 |
| --- | ---: | ---: | ---: | ---: |
| Existing MA-B/P + BM25 | 7 | 12 | .7778 | 3 |
| Label MA-B/P + BM25 | 11 | 12 | .9583 | 3 |
| Label baseline + sparse gamma=0 | 8 | 12 | .8333 | 3 |
| Label baseline + M2 | 8 | 12 | .8333 | 3 |
| Label baseline + M2 without added label edges | 9 | 12 | .8750 | 3 |
| Sparse channel alone | 1 | 6 | .2508 | 3 |
| M2 channel alone | 1 | 7 | .2536 | 3 |

Standalone M2 has one more top-5 hit than sparse, but neither provides incremental top-5 hits to a baseline that already retrieves all targets. Equal-weight addition harms exact ranking: reversed IP, version, C++ and cross-session name cases regress while one date case improves. Removing label propagation edges recovers one top-1 result but does not restore baseline. Unknown IP/version still activates fragments; no-target rejection not solved.

Median local propagation time only: sparse 0.242 ms, M2 0.287 ms, M2 without added label edges 0.264 ms (tiny synthetic graph; excludes construction, candidate recognition and I/O). Do not extrapolate to production. Current results do not justify unconditional M2 fusion. Retain exact label evidence and the existing direct channels. Next, evaluate a fresh set of natural multi-hop queries where existing channels miss targets and negative queries with overlapping structural fragments; compare M2 vs gamma=0 and actual existing fusion before deciding a supplementary trigger or a production rollout. No additional tuning to this regression set.

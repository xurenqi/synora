# T34 — Context-dependent attention value
2026-12-08. Independent authored counterfactual context experiment, no production MA/ACE modifications.

Fixture context_value_t34.json blob 8271c8f3da781780d5d413bb69c14dcde90bcba2, frozen commit 851e9403de3c5b83dc80a7519925f002fd5094d5 before scoring. 12 episodes × 3 records = 36-record shared archive. Each identical current query has four preceding goals: three with distinct useful records, one explicit no-recollection request. 48 instances, not independent histories. Gold grades 2 useful, 1 possibly useful, 0 no added value, -1 unwanted when explicitly declining. Same author, intentionally constructed, not independent labels or actual response evaluation. Explicitly declined recollection treated as unwanted for all candidates. Other episodes assigned zero value in positive contexts. Grades and net utility illustrative, not human preference or causal benefit.

Fixed unique character bigram cosine; query-only, preceding context-only, sum of both, query top6 then sum rerank. At most one output; zero similarity abstains. Two optout variants use hand-coded explicit phrase regex from known corpus (not a trained or validated general intent classifier). All methods scan 36 records; rerank6 only restricts candidate selection, not actual retrieval compute. Tie-break query score then ID. No learned models or API calls.

| Method | useful /36 | possible | irrelevant | unwanted /12 | abstain /48 | off-episode | all 3 positive goals correct /12 | net grade |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| no memory |0|0|0|0|48|0|0|0|
| query |10|2|18|10|8|0|0|12|
| context |17|0|11|4|16|10|0|30|
| combined |18|1|17|10|2|4|1|27|
| rerank6 |16|1|13|10|8|0|1|23|
| combined optout |18|1|17|0|12|4|1|37|
| rerank6 optout |16|1|13|0|18|0|1|33|

Query-only cannot choose distinct records from identical input across contexts. Combined changes picks across positive contexts in 9/12 episodes, but gets all three correct in only 1/12. Context-only changes picks in 12/12, but never gets all three correct and returns 10 off-episode records overall. Explicit phrase gate correctly suppresses all 12 authored optouts; not independent generalization. Rerank6 avoids cross-episode returns but misses useful records. Context-only baseline net grade exceeds combined without optout; simple fusion not uniformly superior. No confidence interval or significance claim, no actual user data or downstream model benefit measured. Not proof that any scoring function understands context. Query-only impossibility under fixed query and fixed archive is structural, not a population accuracy estimate.

Actual JS isolate execution 51ms excluding reads; scorer blob e0b29c450b8310ed07938b98885277f2d53a8532, 2935 chars verified. Counts, query invariance, no-memory and archive size assertions passed. Node CLI not independently run. Reproduce: node context_ranking_t34.mjs context_value_t34.json.

Next: distinguish explicit user instructions (ACE honors them directly) from inferred value; retain query and goal signals independently; independently authored paraphrases and negative cases without explicit optout, assess equal budget and actual response gains rather than fitting this fixture. Pretrained NLI still pending, not rerun. No production, ACE, Codex branch, user data or inference API changes.

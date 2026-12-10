# Chinese two-hop associative graph diagnostic — 2026-12-10

## Data access and scope
Following typed relation ablation, use an actual multi-hop retrieval task rather than repeatedly tune single-fact Timl ranking. Reviewed MuSiQue (official StonyBrookNLP/musique, CC BY 4.0) and Chinese X-Hop. X-Hop LICENSE path returned 404; did not use its data. MuSiQue fixed public mirror dgslibisey/MuSiQue revision 763b65f844118a148e92bb88e7de5cb191b4c5dc, published SHA256 15fa63794d18a94ce12411aca6e2327e65b6e83b0b1490efab3f1962e48abf3b, download job 0c50abce-eae0-49e5-9e50-1c8628ffb8f1 failed exit 28, TCP 443 connect timeout 6s; no verified data acquired. Reviewed Notion existing download timeout experience, switched sources without repeated network retries.

MLPQ authors (https://github.com/seu-kse/MLPQ), README states GPLv3 and DBpedia-derived bilingual path QA; separate LICENSE lookup returned 404, underlying data rights not separately verified. Used a limited public diagnostic sample without publishing source records or incorporating them into product training; retain attribution and verify data-specific licensing before redistribution or training. Official file datasets/Questions/en-zh/2-hop/r2r_zh_en_question_zh, master blob be82f46836b286f548475d0d466b9843d3612a0c, seven fixed 24-row blocks starting at 1, 501, 1501, 2501, 3501, 4501, 5501. 168 Chinese questions, two explicitly labelled triples each, exact pivot names match. Transfer jobs 89609cbf-621a-4d0d-a97d-edb251136a02, 06909bd1-b557-4390-8ad4-8a862b681560, 4fcd2dc5-254a-4066-8841-2ad5ae21f6d5, 8f219926-6f72-4c18-8199-d8f1315fb6e5, 6a12f5c3-57dc-431c-99de-4a32ca2ae4a9, 6d2c8543-e7d0-4cd7-86cd-3c124fc64b8c, 5e088304-7b41-473a-9e58-13a9d225711d all succeeded, hashes fixed in H manifest.

## Method
Code 0e4de9d515fbc00c0dd353b40f2656057bcf7c29, blob dba4b4d4208d8135139aa6ecf91f1fffad677ce9. Sync e6d99867-07f4-47aa-9b0d-45378803d613 succeeded, exact source hash verified. Pooled all sampled gold triples into ONE shared deduplicated corpus before query processing (80 triples, 83 entities), not per-question gold-only pool; persist SQLite exact object-to-subject links (197 directed). No query-specific gold path adjacency, intermediate answers or labels used at inference, but corpus constructed from labelled paths, so intentionally closed and favourable to structure; not independent full KB, no distractors from outside sample, no train/test separation or statistical generalization. Repeated templates and pivots. Chinese relation schema glosses fixed before evaluation after inspecting public schema/examples. Reuse BGE-small-zh CPU, same corpus and feature definitions for comparisons. Dense direct; anchored direct + .3 exact longest subject mention; followup global keeps first anchored result and ranks remaining triples by .65 relation similarity to subject-masked query + .35 full direct cosine; graph followup uses exactly same score and first seed, prioritizes stored outgoing links, global fallback; joint graph scores paths from top five seeds. No fitting. Compare complete two/four-evidence budgets, not generated answer correctness. R1 not tested on this new task.

## Actual results
Tencent job c76b1057-3d1a-482f-9570-11ff2d2a626b exit 0. BGE encoding and eval 1.763s, excludes model init, graph creation and job overhead.
| Method | First correct /168 | Complete@2 /168 | Complete@4 /168 | Gold@2 /336 |
|---|---:|---:|---:|---:|
| Dense |137|42|65|184|
| Anchored |168|44|68|212|
| Followup global |168|49|60|217|
| Followup graph |168|159|165|327|
| Joint graph |168|159|159|327|

Matched followup graph vs global complete@2 49/168 (29.2%) -> 159/168 (94.6%); +110 complete cases, +65.5 percentage points. Complete@4 165/168 (98.2%) for graph. All 168 anchored seed first hops correct, so these numbers chiefly isolate second-hop candidate restriction; cannot infer real-world entity resolution or automatic extraction performance. Error job cb8e8636-4a0c-44ec-bc10-c158ac655aa7 succeeded: all 9 remaining incomplete@2 cases ask platform generation using Chinese wording 发展历程; selected developer/type/predecessor instead. Six recovered in top4, three still missing. Do not tune this exposed set to inflate metrics.

Artifacts /home/ubuntu/synora-research/ma-graph-0d31121/mlpq-public/diagnostic-v1: report.json SHA256 6501f4272dc2ded992cee067b778da4357a6efed4ddaf8c4812b858ebe2a6ef6, rows.json SHA256 8ef91cc841f5f378329a7ebf7850106cabf05ac7c7a9dc84eadd7cabc5c9a8d8, graph.db SHA256 ab77b1037bb3cdfbcab1cd73c87a383953aed285d96e5d7192e8327069774052.

## Decision
Keep exact directional entity bridge as promising mechanism for prebuilt typed memory graph, not replace MA or claim production accuracy. Next evaluate relation matching under unseen entity/pivot/template groups, independent KB facts and distractors, ambiguous identity and incomplete paths, and automatic source annotation. Need independently licensed multihop passage dataset for long-text evidence; verify data rights before using MLPQ for training. No production changes, paid requests, private data or persistent training. Preserve 92 untouched Timl holdout.

# Frozen cross-encoder comparison — 2026-12-10

Model: Xenova/bge-reranker-base revision cbd4c47f870c4bb77534e06b8853de9c6e958b82, original BAAI model MIT. https://huggingface.co/BAAI/bge-reranker-base ; https://huggingface.co/Xenova/bge-reranker-base/tree/cbd4c47f870c4bb77534e06b8853de9c6e958b82 . Quantized ONNX SHA256 dd98f3e67837d23210a6b7550c08cced4f61845b940ac45be3565840a10f3244; tokenizer SHA256 48564c5c7d3fa64d85d95e65414a542385f88b0f128fd8d4163fd7a57f2be05c. Both verified by download job 0f52fc62-1959-49a3-aa79-6ef9e71b24e0 (success), independent research cache `/home/ubuntu/synora-research/bge-cross-cbd4c47`.

Smoke 0f843700-00b5-40d7-b3f8-d564aff1b9fc success: load .598s; four synthetic query-document pairs 1.038s, peak 557232 KiB. Raw logits: self likes orange 2.9330, friend likes orange 2.7901, dislike apple -2.4101, fruit topic -1.3258. This is a frozen pretrained model, not a fine-tuned MA model.

Full experiment uses unchanged V2 data SHA256 4068f0f0c568d4a2485779960b46f7a140486fe566fb2d723831345ff5aa3237; 64 dev /80 test groups, 435/544 pairs. Source cross_compare.py initial 3baab7b37c4e60f2e07404e9c7b2954e5ab443ce; remaining-group support 09318d930a7c00a52f8b25e2373b0e067808f99a, blob fdb607978c31567b6b4e743a39d111270cf349e6. No re-training or test-derived threshold changes. Each split's first 20 scores concatenated with remaining 44/60 scores in original data order; labels, group indices and negative kinds reconstructed from frozen data.jsonl; use train.calibrate on full dev scores and train.metrics on dev/test. Baselines use V2_REPORT full frozen split metrics, not first-20 subset estimates. Raw score threshold 3.9153807163238525 selected on dev only.

| Model | Dev Top1 | Test Top1 | Test MRR | Correct accepted | No-answer false accept |
|---|---:|---:|---:|---:|---:|
| BGE cosine |15/51|18/64|.55677|13/64|5/16|
| R1 |17/51|22/64|.58151|22/64|11/16|
| V2 trained head |17/51|29/64|.66589|11/64|1/16|
| Frozen cross-encoder |20/51|31/64|.68125|29/64|6/16|

Cross test errors: category 10, relation 3, time 10, polarity 5, subject 5. Initial first-20 test subset 12/16 correct vs R1/V2 8/16; full evaluation only 31/64 vs V2 29/64. Do not overstate improvement from the small subset. Full synthetic result, not actual user accuracy or complete MA/ACE. No-answer threshold transfer is weak; no equal-coverage comparison. Cross-encoder costs around .51-.57s median per six/seven-candidate group in four isolated batches, peak 557980 KiB. Batch wall elapsed 13.045+25.028+14.246+35.209 = 87.528s; excludes transfer and baseline. CPU single-thread, no production request latency measurement.

Verified jobs dev first20 36f45045-dc40-4f73-a085-fa0241cd9a51; test first20/baseline/summary a9d26151-c03b-4870-9238-8282e26fb3f9; remaining dev ddb33f9f-aff8-4871-8f80-fd1e4ab27de5; remaining test/full report f4c256c8-8b68-4bd2-ac54-d02c6a05b12d, all succeeded. Full report `/home/ubuntu/synora-research/ma-relevance-cross-3baab7b/full_comparison.json`; raw scores in run/ and tail/.

Decision: no production integration. Cross-encoder is promising as a separate signal/teacher, not automatic truth or sole relevance scorer. Next freeze external Chinese evaluation; PerLTQA (Du et al., SIGHAN 2024, https://aclanthology.org/2024.sighan-1.18/, https://github.com/Elvin-Yiming-Du/PerLTQA, CC BY-NC 4.0, independent noncommercial evaluation only); TimlMemBench (https://github.com/lyirs/TimlMemBench, code MIT/data CC BY 4.0, 117 Chinese synthetic samples, 979 questions per README) is a candidate for evidence/activation and update tests. No benchmark data downloaded or evaluated yet. Avoid tuning on exposed V2 test, prefer dev-only feature fusion or teacher/student training with independently verified labels, compare time/polarity/subject/category and abstention under matched coverage. No paid API, private histories or production changes; no ongoing training process.

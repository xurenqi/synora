# MA relevance V2 — 2026-12-10

Source 95a31a59c8352d208f1a888784e8d237efe9ad8a, train_v2.py blob 0edf3fc8fd3c21caa9838095a1fae8a327136a05. Tencent job f926305d-16de-4b88-bcff-de735b49b76b succeeded, elapsed 54.094 s. Initial raw download c9ddeca6-d5ae-4205-9cdc-6b2e938dd684 timed out before training; isolated source sync and blob verification succeeded. No paid APIs, no production deployment.

624 groups (480 train /64 dev /80 test), 4243 candidate pairs (3264/435/544), 24 new domains, preference/use/purchase relations, independent template/domain split. Dev selected L2=1.6. Dataset SHA256 4068f0f0c568d4a2485779960b46f7a140486fe566fb2d723831345ff5aa3237. Artifacts: /home/ubuntu/synora-research/ma-relevance-v2-95a31a5-sync/run/.

| Model | Train Top1 | Dev Top1 | Test Top1 | Test MRR | Correct accepted | No-answer false accept |
|---|---:|---:|---:|---:|---:|---:|
| Cosine |159/384|15/51|18/64|.55677|13/64|5/16|
| Actual R1 ranker and original 1to1 gate | — |17/51|22/64|.58151|22/64|11/16|
| V2 linear head |222/384|17/51|29/64|.66589|11/64|1/16|

V2 test top1 errors: category 5, time 16, polarity 9, subject 2, relation 2, topic 1. Test is distinct from V1: do not compare raw scores across different tests. R1 runs actual retrieval signals, frozen ranker and original gate on isolated candidate groups with same day and no parent; not full production MA/ACE, feedback, chronology or natural multi-turn data. V2 dev-calibrated threshold is conservative; correct acceptance worse than R1. No-answer false acceptance and correct acceptance are measured separately, not equal operating point comparison. Small synthetic held-out sets, no external benchmark. Do not deploy.

Next: freeze independent external evaluation, compare pretrained cross-encoder (e.g. Xenova/bge-reranker-base pinned cbd4c47f870c4bb77534e06b8853de9c6e958b82, quantized ONNX 279 MB, SHA256 dd98f3e67837d23210a6b7550c08cced4f61845b940ac45be3565840a10f3244, https://huggingface.co/Xenova/bge-reranker-base/blob/cbd4c47f870c4bb77534e06b8853de9c6e958b82/onnx/model_quantized.onnx). Model not downloaded, tokenizer and runtime compatibility not yet verified. Prefer richer relation/time supervision and confidence calibration, no tuning on exposed tests.

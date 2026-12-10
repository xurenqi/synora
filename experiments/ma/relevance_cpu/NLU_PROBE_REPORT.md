# Pretrained NLU capability probe — 2026-12-10

Goal: complement MA with pre-trained text understanding, not replace all ranking or retrain Chinese from scratch. Frozen synthetic tests: nli_diagnostic.py (36 labeled premise/hypothesis pairs, commit 5a376b97414dd9968358e9c6621b5984c9faea41; not executed), nlu_retrieval_probe.py (18 queries, 54 candidates, commit fb6a49fbf2350181e9e1b5bc3b6c0030a0044c1d, blob 75da06262e211e1671a40dc3bf0e03bc4303dad5). Six categories, fixed gold rotation, no training and no official holdout use.

Tencent actual task 7632a3c9-f950-49c5-8bab-624a62ab77ed succeeded, exit 0. Reused existing isolated source, research venv, BGE and BGE-reranker-base INT8. R1 signals/rank only, no live ACE/MA gate; three candidates per question, all answerable.

| Category | BGE | R1 | Cross |
|---|---:|---:|---:|
| Subject |1/3|3/3|2/3|
| Relation |3/3|3/3|3/3|
| Negation |3/3|3/3|3/3|
| Time |3/3|3/3|3/3|
| Category |3/3|2/3|3/3|
| Certainty |2/3|2/3|3/3|
| Total |15/18|16/18|17/18|

BGE/R1 combined runtime 3.252s, median query .164s, peak RSS 213788 KiB; cross runtime 6.109s, median .154s, peak RSS 556640 KiB. These are independent-process synthetic three-candidate results, not live latency or a statistically reliable superiority claim. Output directory /home/ubuntu/synora-research/nlu-probe-fb6a49f/. baseline.json SHA256 7144d891b9e33c786323a52867e8fe2292447eb6855808c0d90909fc0907dd63; cross.json SHA256 fa9da47afe0f6a1ff3926bfd00afd8ca940c2289530a3d97901eea23139f0eaa.

New candidates: [Erlangshen-Roberta-110M-NLI](https://huggingface.co/IDEA-CCNL/Erlangshen-Roberta-110M-NLI) (Apache-2.0, main model PyTorch bin, safer format/conversion still needed); [mDeBERTa-v3-base-mnli-xnli](https://huggingface.co/MoritzLaurer/mDeBERTa-v3-base-mnli-xnli), pinned ONNX revision 704310ca0bb8eb15bca150fc1e11083cd423dd02, upstream commit publishes LFS SHA256 7d39629484bdad052176a0cff26ffe408d8c2b69c7abd242716fee320badd661 for quantized file (verify file pointer, license, tokenizer and config before use); [PaddleNLP UIE-nano](https://github.com/PaddlePaddle/PaddleNLP/tree/develop/slm/model_zoo/uie), official extraction model; third-party ONNX base candidate needs provenance/license verification. NLI class scores are not relevance probabilities, and a hypothesis requires correct subject/time; no automatic hard suppression.

Official HF metadata query cab6ca2a-5df9-4843-a53f-ffbe30ce6b6a returned network unreachable for all three; public mirror metadata query 18e7e141-099e-48ce-9213-25b0f06c603d returned HTTP 429 for all three; tool exit 0 reflects handled exceptions, not access success. No retry against rate limit. New weights not downloaded or executed. Next: use authorized normal model distribution when available, verify pinned artifacts, use frozen NLI diagnostics and add separate UIE span/relation diagnostics, then compare on independent shared retrieval candidates against R1 and existing cross before considering fusion. No production changes, private data, paid API, persistent process.

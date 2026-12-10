# Erlangshen original-weight NLI diagnostic — 2026-12-10

Official publisher [Fengshenbang/Erlangshen-RoBERTa-110M-NLI](https://www.modelscope.cn/models/Fengshenbang/Erlangshen-RoBERTa-110M-NLI), revision bc3dfd5e05b53f86005f4e55995db8281f8a680d, Apache-2.0. Download task 2d2da064-9771-4daf-9c12-8fb719be375f succeeded: pytorch_model.bin 409163949 bytes SHA256 3ee7de12d0dc27d21a3e4a8713e270fa431102c20d74351b876d76f9c8a30b03; config.json 931 bytes SHA256 bb64591cc2f1580f30f0b34d634eb96f7b5f95ebacb86078076381ed0afd6986; vocab.txt 109540 bytes SHA256 45bbac6b341c319adc98a532532882e91a9cefc0329aa57bac9ae761c27b291c. Matched official ModelScope metadata and label mapping against upstream HF config; not independent HF weight hash verification. No quantization. Root /home/ubuntu/synora-research/erlangshen-nli-bc3dfd5.

Runtime check a90a3efc-7337-4f81-b4bf-aef75a976c3f: Python 3.12.3, memory.max 536870912, CPU PyTorch and public package source available. CPU wheel job bd453e77-785c-4b6b-b7cf-d6bca8f61846 succeeded, torch 2.8.0+cpu wheel 183.9MB SHA256 cb9a8ba8137ab24e36bf1742cb79a1294bd374db570f09fc15a5e1318160db4e; checkpoint ZIP. Separate venv install task 097517b9-8e5a-42b6-98a8-d80c4be1e067 succeeded, torch 2.8.0+cpu, transformers 4.51.3, numpy 1.26.4; pip check passed, dependency versions recorded in runtime-requirements.txt, no global changes or altered limits.

Frozen evaluator erlangshen_nli_fp32.py commit 2cfbdafc043434fe31b773c8aed57a89cab77a66, blob dd0ad23908776216d9217ebe1d5789ae20a2c5f4. Uses official BertTokenizer/BertForSequenceClassification, torch.load(weights_only=True,mmap=True), strict expected weights and no remote code; model assigned from original tensor storage. Same 36 frozen cases from nli_diagnostic.py blob ed421c32e89395a65f3e435698cc3f68225453ac, no tuning. Actual task 53f3db6a-9d7f-4654-ad16-fbedcec35481 succeeded exit 0, 14 sec task wall time.

| Category | Previous Xenova mDeBERTa INT8 | Erlangshen original |
|---|---:|---:|
| Subject |0/6|4/6|
| Relation |1/6|5/6|
| Negation |2/6|4/6|
| Time |1/6|5/6|
| Category |3/6|6/6|
| Uncertainty |1/6|5/6|
| Total |8/36|29/36|

All 12 entailments and 12 contradictions correct; 5/12 neutral correct (six neutral predicted entailment, one predicted contradiction). Failure cases: friend's preference, sister's profession, ability vs liking, not disliking vs liking, no rejection vs acceptance, last year's employment vs current, question about possibility vs completed event. Model-only benchmark, not MA retrieval accuracy, not representative population estimate. Difference does not isolate quantization effect because models and runtimes differ. Original weight candidate is promising for explicit polarity, not reliable as unconditional entailment/subject gate. Prior mDeBERTa export remains rejected; no claim about full precision mDeBERTa.

Single-thread median 113.35 ms/pair, peak RSS 592824 KiB (~579 MiB; RSS includes mapped/shared file pages and is not cgroup charge); load 0.163s excludes framework import and first mapped weight page access. Output erlangshen_result.json SHA256 3c9adf420ddb26f2b1e738a81312fc5fc751b58388bd2c10f70e754596eed495. No live latency or combined-model memory claim.

Next: retain Erlangshen as research candidate, test UIE for independent subject extraction and then measure explicit NLI feature benefit on shared official train/dev candidates using evidence-bound hypotheses, preserve current R1 on uncertainty, keep 92 untouched holdout questions independent. No deployment, paid API, private conversations or persistent process. No further work on failed INT8 artifact. UIE not yet tested. MiniLM source metadata check a5befcd7-e3f7-4479-ad62-c08521137eff: author's ModelScope repo 404; other details not available in returned result; no alternative model downloaded.

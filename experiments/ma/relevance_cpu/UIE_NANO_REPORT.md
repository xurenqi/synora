# UIE-nano zero-shot extraction — 2026-12-10

Goal: complement MA and Erlangshen NLI with subject/relationship extraction; not replace semantic retrieval. Official PaddleNLP UIE-nano original weights (4 layers, 312 hidden dimensions, ~18M params), official resource table paddlenlp/taskflow/information_extraction.py Git blob 19459187a3b873634a52c7703f092867529d1c08. Public ModelScope third-party candidates 404 (b20bfc7e-e1ff-46d6-b0a5-25ae3f77201d); used normal official Baidu distribution instead.

Download job 8bf26d01-6f72-442b-aac8-068e03b5cdc7 succeeded. model_state.pdparams 71659589 bytes, official MD5 48db5206232e89ef16b66467562d90e5, local SHA256 10b2d2f9f82e6ba22ffb04e7f0d7160a8af8bc592ceda8a59efc99d138358866. Config MD5 e0e0a2c0d9651ed1a8492be5507590a9 SHA256 e52d4051a2755851c4ced75cf1361cc845a8a0299a406b1624182ada9d08508a; vocab MD5 1c1c1f4fd93c5bed3b4eebec4de976a8 SHA256 8b99e7ded859fe015d33329c4a6d75cfba7784cfe8d82db7551fbf481f262fbb. Exact publisher MD5 matches; SHA256 recorded locally, not an independent upstream SHA256. Manifest /home/ubuntu/synora-research/uie-nano-48db5206/manifest.json. Official assets evaluated privately; public redistribution license for weights not independently established; do not redistribute.

Static file format inspection 8fb6011a-3241-4b34-acac-92ac18734e77 succeeded. Reused Erlangshen's isolated CPU PyTorch/Transformers environment. Local implementation of ERNIE+two extraction heads based on PaddleNLP modeling.py and HUSTAI/uie_pytorch parameter mapping. Restricted unpickler permits three NumPy array reconstruction globals only, verifies pinned checkpoint SHA256 and exact float32 arrays, strictly maps all tensors and shape matches, no remote model code. No quantization, no threshold fitting. Not independently compared numerical outputs against native Paddle, so runtime parity remains unproven.

Frozen complex 24-case diagnostic commit 65b200b4112a6cc426cba98ab5abfc02d824fff1 blob 374dd9c08cbf192c9b582b521a1d10a3d1308196. Initial combined request invalid (UTF8 size likely over command limit; no job created); source sync job 28dd1cd0-c4e6-4053-ab89-ea183305ee66 verified Git hash, separate run af13c303-1d8d-407e-bed0-80b524285328 succeeded. Exact set-match results:

| Capability | Exact |
|---|---:|
| Subject |1/6|
| Relation |2/6|
| Time |2/6|
| Certainty |4/6|
| Total |9/24|

All four positive relation prompts returned empty; two correct relation items were empty gold. Confuses friend/sister/neighbor with named person, ignores negation in subject case. Median 9.067ms/prompt, RSS peak 394100 KiB (~385MiB), load .395s excludes framework import. Output uie_result.json SHA256 82f36dbf3237d9ea0fde34ba4042e2cbf4b7146236887781268666b1c9933c0b.

Separate standard-schema sanity diagnostic commit 6013fdf465b0b07b2825d3d733c5ca45975f1a06 blob e60a29b7f2ab2d83bc64ff78147d3024058fe9b4; job 445d49d7-5ee8-4f9b-bea7-5f925bca33e4 succeeded. 9/12 exact: entities 5/6, relation 4/6. Person name, city, explicit dates, court, spouse, occupation, named friend recognized. Friend role omitted in generic person schema, preference and doctor relation missed. Median 7.505ms, standard_result.json SHA256 531923a2cf8e446345dc66f85852a329ca78642391b614301030448f535274a5. These manually designed separate sets are small, different difficulty, not a direct accuracy improvement or comparable to NLI/MA ranking tests. Full nested relation extraction not evaluated; some open-ended prompts and exact span labels may be ambiguous.

Decision: do not adopt UIE-nano as subject/logic gate. Retain only as experimental lightweight explicit entity extractor; stronger UIE variants or established syntactic parsing/coreference alternatives may be investigated if needed, but priority is actual incremental MA retrieval benefit. Next: evaluate Erlangshen auxiliary evidence-bound NLI scoring on official Timl train/dev and preserve R1; evaluate whether UIE features add benefit rather than always running all models. Keep 92 unseen holdout questions independent. No production modifications, paid API, private data, or persistent jobs.

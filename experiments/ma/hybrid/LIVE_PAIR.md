# Fixed live MA comparison

Four synthetic cases (two useful old memories, one explicit refusal of recall, one current correction) with independent temporary databases for every arm. Each pair runs the existing B route with MA off/on in alternating order. The actual local Node worker is used. Stub mode verifies transport and candidate availability, not model intelligence. Live mode requires both operators' configured provider environments (the existing rebuild.host.configured_providers contract); no automatic key extraction or production database access. The current environment lacks both configured API keys and provider DNS connectivity, so real inference is not claimed.

Run from a checkout with Python 3.12, Node 22 and rebuild requirements installed:

    python -m evals.ma_live_pair --out ma-dry-results

For an authorized, networked local environment, supply the existing DEEPSEEK_API_KEY, DASHSCOPE_API_KEY, SYNORA_DEEPSEEK_MODEL, SYNORA_QWEN_MODEL and SYNORA_QWEN_ENDPOINT through the operator's private environment (never paste keys into chat or Git). Then explicitly run:

    python -m evals.ma_live_pair --live --out ma-live-results

At most 16 actual API attempts, one per role per arm, output cap 512 tokens per call. No automatic retries, stop after an incomplete/failed arm. A second requested call is blocked and the arm marked invalid; therefore this measures a bounded B path rather than unrestricted application behavior. Existing local lookup is not disabled. Started/result files are written in a fresh directory and cannot be overwritten. Uncertain calls are not automatically repeated. Results record model IDs, actual returned usage/cache fields and elapsed time separately; missing usage remains null. Marker checks are not semantic accuracy. Inspect paired actual replies and selection statuses; do not treat dry responses as live results. No production change or secret transfer.

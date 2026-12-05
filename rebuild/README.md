# Synora independent rebuild (development)

This new application has its own database and WSGI composition. It reuses
generic Store, Runtime, CompatibleProvider and CallLedger only, not the old
chat host, activation, identity database, gateway or migration code.

- Standard HTTPS authentication: Cloudflare Access signed application JWT,
  fixed issuer/audience, explicitly configured owner email. No trusted raw
  email header or anonymous fallback.
- Standard model configuration: owner-managed server environment. Browser
  offers authenticated model configuration, with write-only keys stored in a
  new instance private 0600 settings file; environment configuration remains optional. DeepSeek and Qwen use their
  OpenAI-compatible HTTPS endpoints. Set the actual model IDs for the account.
- Config variables (no values or secrets are included):
  SYNORA_ORIGIN, SYNORA_ACCESS_ISSUER, SYNORA_ACCESS_AUDIENCE,
  SYNORA_OWNER_EMAIL, SYNORA_DATA_DIR, SYNORA_DEEPSEEK_MODEL,
  DEEPSEEK_API_KEY, SYNORA_QWEN_MODEL, SYNORA_QWEN_ENDPOINT, DASHSCOPE_API_KEY.
- WSGI factory: rebuild.host:create_app. Requirements: gunicorn, PyJWT
  with cryptography, and filelock (the rebuild package extra). Bind only to the loopback interface behind the verified
  HTTPS ingress. A production owner must provision new credentials, a separate
  data directory and explicitly authorize installation and activation through
  the supported server management process. No old release is authorized by
  this candidate, and no old grant or configuration is transferred.
- Offline tests: python -m unittest discover -s rebuild -p 'test_*.py' -v

Phase one excludes group chat, structured cognition, memory retrieval,
streaming and background inference. Per-session native file locks coordinate active calls on the local instance filesystem. Interrupted pending turns recover from a saved completed call receipt when available; otherwise they are marked uncertain, with no automatic model replay. Use a local filesystem that supports native locks, and do not run older versions that do not use these locks against the same active database. Browser
and real provider/HTTPS acceptance are still required before public service.

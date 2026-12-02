# Foundation v0 (experimental)

No third-party AI framework, no automatic inference, no production data migration. Python 3.11+ and SQLite from the standard library. Use an independent database. No live API keys are needed for tests.

- Blocks: stable IDs, custom kinds, JSON attributes, parent links, explicit revisions and references; optimistic concurrency checks and durable mutation events.
- Knowledge: text blocks and literal search with optional SQLite FTS5 trigram acceleration. Explicit bounded local UTF-8 text import records filename, byte count and SHA-256; no PDF ingestion or vector search yet. File import is a trusted local Linux caller interface.
- State: use blocks with JSON attributes; writes and change events are transactional. No cognitive semantics built in.
- Models: operator-configured OpenAI-compatible HTTPS endpoints, mock provider; explicit model calls require a persisted triggering event. Durable call ledger deduplicates (event, provider, slot), rejects changed payloads and never resends pending/uncertain requests. Successful results and usage receipts commit together. Usage retains raw fields plus normalized observed token counts/cache ratio; unknown metrics remain null. No automatic loop. This is local deduplication, not provider-side exactly-once execution; pending/uncertain calls need manual reconciliation, which is not implemented yet. Distinct slots are explicit trusted application decisions.
- Context: ordered block bodies from a single SQLite snapshot plus caller-supplied messages. No hidden prompt, compression or tokenizer; exact token counts and cache hit reporting depend on provider usage.
- Events: persistent ordered log and explicit in-process handler dispatch. Durable ordered consumer checkpoints, one in-flight lease, receipts and explicit uncertainty resolution are available. Expired deliveries stop rather than replay; a trusted operator must confirm the outcome before retrying. An explicit bounded runner executes at most one event per step, skips unhandled topics without model calls and records uncertain handler outcomes. No autonomous polling or time-based scheduling yet.
- Tools: local explicit allowlist dispatch, no MCP transport yet.
- Studio: local read-only HTTP inspector, not an internet-facing service; do not expose through public proxy. No multi-tenant authentication or editing UI.
- Backups: SQLite backup with structural check, private staging and atomic no-overwrite publication. Restore by opening the backup copy at a separate path.

Run tests: `python3 -m unittest discover -s tests -v`.
Run inspector: `python3 -m synora --db data/synora.db`.
Keep runtime data and credentials out of Git. Existing Yuexi services are not modified.

## Independent group chat (local prototype)

The chat application is distinct from Studio. Rooms can have human and AI identities; a private conversation is a two-member room. Room membership gates history, messages, and member lists. The authenticated session determines the sender. The operator provisions identities, rooms and short-lived access tokens locally. Adding/removing room members is a trusted Python operator API. Tokens are stored only as SHA-256 digests. Browser login uses an HttpOnly, SameSite=Strict session cookie, with Secure and a host-only prefix in configured HTTPS mode; refresh restores the session, logout revokes the token. Bearer credentials remain supported for trusted API clients. Message retries use an identical per-sender per-room request key, and the message plus event commit atomically. Replies must refer to the same room. Browser refresh uses incremental HTTP polling, not model inference.

Local test setup (run only in a separate test database):
```sh
python3 -m synora.chat_web --db data/chat-test.db member "Member A"
python3 -m synora.chat_web --db data/chat-test.db member "Member B" --kind ai
python3 -m synora.chat_web --db data/chat-test.db room "Test room" MEMBER_A_ID MEMBER_B_ID
python3 -m synora.chat_web --db data/chat-test.db session MEMBER_A_ID
python3 -m synora.chat_web --db data/chat-test.db serve --port 8767
```
Open http://127.0.0.1:8767 and enter the issued token. Treat tokens as credentials; never commit them or print them into shared logs. For remote development use an authorized loopback SSH tunnel, not an unauthenticated public reverse proxy.

This is a text-only local prototype, not a deployed public website or live AI chat. The optional explicit AI target is persisted with the message. A trusted operator can bind AI member IDs to registered runtime providers and pass ChatRouter.handle to the existing EventRunner for chat.message. Ordinary messages and all AI-originated messages skip inference; a human target must be a member of the same room. A request targets one AI, uses at most 20 room messages through the triggering message and a 16000-character context cap. The durable call ledger and message keys prevent blind resends and duplicate replies; changed provider bindings after a call starts are rejected. An opt-in worker CLI is available; no worker is started by default, real provider activation is explicitly gated, and there is no automatic reply policy, files/voice, invitations or public sign-up. Membership currently grants existing room history. Adding a member does not share private cognition data. Message events are internal trusted-runtime records, not exposed through the chat API. The server supports an explicitly configured exact HTTPS public origin with Secure cookies and HSTS, while binding only loopback; this is for a trusted TLS reverse proxy that preserves Host and enforces HTTPS. Proxy installation, hostname, actual TLS/browser verification, rate limiting, operational hardening and public rollout are pending. No trust in forwarded identity headers. Never expose the local HTTP listener directly. Real-time push, provider setup/worker activation and visual browser acceptance are pending. Studio remains separate and local.

### Operator-controlled worker

Save the following example outside the repository or under ignored data/; use the actual AI member ID:
```json
{"providers":{"mock":{"kind":"mock"}},"bindings":{"AI_MEMBER_ID":"mock"}}
```
Run a bounded one-shot worker:
```sh
python3 -m synora.chat_worker --db data/chat-test.db --config data/worker.json
```
The same durable consumer resumes after restart. With explicit --follow the process polls for events; --max-events sets the per-run processing bound, not a daily quota. Default 20 events, including skipped events. It exits on uncertainty or a signal (after in-flight work returns). No event means no inference. Do not start it on a database containing unreviewed old requests. For real providers, set kind=compatible, endpoint, model, key_env (environment variable name only) and an explicit integer max_tokens; additionally pass --allow-network. Never put key values in JSON or command arguments. This has not been tested against real model services. Provider output budget is included in the request fingerprint. No public proxy or service installation is performed by the CLI.

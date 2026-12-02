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

# Foundation v0 (experimental)

No third-party AI framework, no automatic inference, no production data migration. Python 3.11+ and SQLite from the standard library. Use an independent database. No live API keys are needed for tests.

- Blocks: stable IDs, custom kinds, JSON attributes, parent links, explicit revisions and references; optimistic concurrency checks and durable mutation events.
- Knowledge: text blocks and literal search with optional SQLite FTS5 trigram acceleration. No PDF ingestion or vector search yet.
- State: use blocks with JSON attributes; writes and change events are transactional. No cognitive semantics built in.
- Models: operator-configured OpenAI-compatible HTTPS endpoints, mock provider; explicit model calls require a persisted triggering event. Provider usage is stored as returned, not estimated. No automatic loop.
- Context: ordered block bodies plus caller-supplied messages. No hidden prompt, compression or tokenizer; exact token counts and cache hit reporting depend on provider usage.
- Events: persistent ordered log and explicit in-process handler dispatch. No durable consumer checkpoints, retry worker or scheduling yet.
- Tools: local explicit allowlist dispatch, no MCP transport yet.
- Studio: local read-only HTTP inspector, not an internet-facing service; do not expose through public proxy. No multi-tenant authentication or editing UI.
- Backups: SQLite backup with structural check, never overwrite an existing destination. Restore by opening the backup copy at a separate path.

Run tests: `python3 -m unittest discover -s tests -v`.
Run inspector: `python3 -m synora --db data/synora.db`.
Keep runtime data and credentials out of Git. The upstream framework and existing Yuexi services are not modified.

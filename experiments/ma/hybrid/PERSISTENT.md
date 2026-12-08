# Persistent MA candidate

Independent research store, no production activation. DSH core remains unchanged; original HybridMA batch mode remains the comparison path. New incremental index stores token sets, document frequencies, directed episode edges, per-cue transition counts and pair weights. Each new event updates only its own statistics and predecessor connections. Lazy 30-day half-life decay on each touched or queried weight is equivalent to the existing batch formula within floating-point tolerance. Query activation and information gain still scan the bounded history; this is not a performance claim.

SQLite transaction serializes writes, stores the versioned full snapshot and checksum per trusted owner, and preserves DSH state, original research events, cue-specific +/- feedback and explicit confirmed-use receipts. Reads do not write; replaying the same observation, rating or confirmation is idempotent. A conflicting event fails the whole batch. Snapshot restore hydrates stored maps without replaying events or re-encoding DSH. Feedback is explicit, reversible, query/context-specific; it does not invent generalization or treat a model's selection as reward. DSH confirmation reinforces stability, not MA graph weight. Original DSH wall clock vs MA event clock remains separate.

The adapter is a local research API, not an authenticated public service. Use a private directory. 512 events per owner, 256 per append batch, no silent eviction, 32 MiB message bound, 8 s worker timeout. Each operation currently starts Node and parses/serializes snapshots; writes replace the whole state blob. No claimed speedup, automatic historical deletion synchronization, online training from real user feedback, or production ACE attachment. The authoritative Synora history is not modified. Next: link the store to owner-scoped original history reconciliation and bounded ACE trials; keep historical deletion and correction semantics explicit before actual deployment.

Reproduce:
  node --test experiments/ma/hybrid/persistent_ma.test.mjs
  python -m unittest rebuild.test_ma_persistent -v

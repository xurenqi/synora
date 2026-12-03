# Explicit cognitive feedback

Last updated: 2026-12-03. Explicit feedback deployed; automatic cognitive scheduling remains disabled.

## Scope

The feedback worker reuses the existing private cognitive space, shared-state experiment, event consumer, model call ledger and shared model gateway. A trusted operator explicitly schedules one bounded step for one AI identity and one configured model principal. A model writes only the approved target state block, with version validation before and after inference. External evidence is immutable. Ordinary chat, idle polling, and completed feedback steps do not schedule model calls.

An optional worker configuration has a `feedback` object with exactly:
- `identity`: an existing AI with a provisioned private cognitive database and chat binding.
- `principals`: an explicit map from principal labels to configured provider names (one to four).
- `targets`: one to eight approved existing state block IDs.
- `reads`: up to sixteen additional existing block IDs in the same private database.

A step can select up to seven approved extra reads. Shared providers use the existing sockets and fixed output budget with structured responses; ordinary chat providers are not rebound. The live worker uses the existing root-controlled grant and readiness checks. This is an application boundary, not a sandbox against code with the same OS identity.

## Trusted operator interface

The worker CLI accepts `--feedback-request REQUEST.json` to persist a request without inference and `--feedback-status EVENT_SEQ` to inspect one event. A request has exactly `principal`, `goal`, `target`, `reads`, and a unique 32-character lowercase hexadecimal `request_key`. No model, public chat message, or automatic trigger can invoke these administrative operations.

The existing chat activation fingerprint binds the entire worker configuration. The offline activation transition in `synora.activation_migration` permits only adding or removing the exact feedback scope, not changing any existing provider, identity binding or cognition settings. It requires the existing fingerprint, a drained public queue, no unresolved public deliveries, no live lease, an existing private AI database, and valid approved block IDs. An exclusive private advisory lock conflicts with the candidate worker and trusted CLI's shared lifetime locks. All old workers, web processes and other trusted producers must actually be stopped before transition; older versions do not hold the new lock. The command's acknowledgement is an operator assertion, not a process supervisor.

The command is `python -m synora.activation_migration --db CHAT_DB --old-config OLD_JSON --new-config NEW_JSON --services-stopped`. It changes only the activation fingerprint and appends an audit row in the same transaction. Cursor, baseline, events, delivery history and model receipts are preserved. Disabling leaves unresolved private feedback receipts intact and re-enabling that identity is refused until they are reconciled; no blind retries. The command does not install the config file or restart services. Back up the non-secret configuration and use a consistent SQLite backup, stop both services, recheck queues, run the transition, atomically replace the root-managed config, and restart both with the same configuration. A file/DB mismatch fails closed. If the file switch fails after the DB transaction, inspect the actual activation fingerprint and restore the matching configuration or execute the reverse transition while still offline. Never reset the cursor or restore an older database over newer messages. Root-managed shared API revocation remains available for emergency denial of new calls.

The dedicated private consumer ignores historical experiment and chat events. It processes one private event per poll alongside ordinary chat, using the existing durable lease protocol. Admission refusal has a terminal per-event receipt. A provider failure may leave uncertain effect; it is not automatically resent. Existing call and delivery ledgers do not guarantee upstream exactly-once. Feedback execution is sequential with chat, so a long call may temporarily affect chat admission readiness.

## Validation

Candidate source tested in isolation: ac3e25ba0c7880b19b7503175715406de21d4058. Eight feedback tests passed, including reversed provider order, structured transport with synthetic gateway responses, CLI activation fencing, private state and evidence boundaries, stale versions, durable receipts, no idle calls, and no blind retry. The immediately preceding candidate a198bc290ee8c38956e0b5f8066b921cd4ea4429 passed six feedback, four shared-state experiment and eighteen chat-related tests; the later source change adds two tests only.

Migration candidate dfae82bb7197335f0ea5df200cbc5f401e3b5952 passed 32/32 targeted tests: six new migration tests, eight feedback tests, eighteen chat tests. The test includes exact public history and private usage preservation, wrong fingerprints and bindings, pending deliveries, active leases, process-lock conflict, invalid targets, unresolved private feedback, and CLI acknowledgement. Tencent job 5647691a-c954-405b-8df1-92ac44efa6f8 exited 0. No production configuration or database was migrated in that test. Do not schedule automatic feedback or migrate another identity's data.


## Production activation — 2026-12-03

Production code: dfae82bb7197335f0ea5df200cbc5f401e3b5952, deployed from the exact tested archive. Previous live release: 418d1ba1dcc90879e92e62d6b0a15989ff64ede5.

- Read-only preflight 12961a96-5983-4ec4-a119-5c2f172f1479: baseline 2, cursor/tail 12, ten completed deliveries, four completed private model calls, no existing cognitive blocks.
- Real authorized worker smoke: job 93fc47f1-e8ac-43f9-b117-db7a3176d562 failed to start under the production systemd read-only home mount. The isolated event remained queued, with zero model calls and zero usage. Diagnosis c9cba115-d3e0-4449-8745-2ea878dc4441 identified the activation-lock write failure. Resume job 6a49fc2d-6aef-471f-b617-b4550cb9f961 reused the original unclaimed event and narrowed the temporary writable mount to the isolated fixture; the production data mount remained read-only. Qwen applied synthetic value 4 at revision 2, then DeepSeek read that state and applied corrected value 9 at revision 3. Both evidence revisions remained unchanged. The original worker was restored. Numeric readback e194de54-5613-4f03-8024-f572efd88045: Qwen 268 input + 11 output = 279 tokens, 1171 ms; DeepSeek 267 input + 12 output = 279 tokens, 449 ms. Exactly two completed calls, 558 total tokens; no retry of a sent call.
- Production deployment d9803731-a77b-414a-93e3-cb2c626360e0 succeeded. Consistent SQLite backups and old/new non-secret config snapshots are in the private feedback-activation.rUPziW directory under Synora data. A single empty state block was provisioned in the existing AI's private database, with explicit DeepSeek/Qwen principal mapping and no additional reads. The existing chat binding, baseline, cursor and four usage rows were preserved. Activation transition 1 was recorded; only the Web and Worker received matching 70-cognitive-feedback.conf release overrides.
- Independent readback 8a292428-1086-483c-bf31-5f190bfcfa04: both units use the fixed release, live lease and fingerprint match, cursor/tail 12, ten done deliveries, both SQLite checks OK, one state block at revision 1, zero feedback requests, four private usage rows. Anonymous local request 401, public Access redirect 302. Both existing model gateways and old Yuexi services remain active.

The feedback CLI is available only to the trusted operator, not exposed to public chat. No production feedback event was scheduled, no private Yuexi memories were migrated, and no model was called during deployment. Ordinary chat remains on its original binding. Do not infer persistent consciousness or automatic cognition from this explicit mechanism. The shared state block is not automatically injected into chat.

Rollback: stop admissions and drain public work; stop the two units, validate their actual activation fingerprint and candidate configuration against the private snapshots, run the reverse activation transition, atomically restore the old root-owned worker configuration, remove only the two release overrides, reload and start the old services. Preserve the existing database and all receipts; do not restore stale backup databases over newer data. Unresolved feedback is retained, and re-enable is refused until reconciled. If the public queue is not drained or the fingerprint differs, abort and reconcile rather than force the rollback.

Next: specify the minimum explicit event-to-feedback admission mechanism and its read/write policy before allowing any automatic feedback; maintain event-only model invocation and bounded calls. Actual signed-in browser chat UX remains unverified.

# Explicit cognitive feedback

Last updated: 2026-12-03. Candidate only; production activation is not changed.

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

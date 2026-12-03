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

The existing chat activation fingerprint binds the entire worker configuration. New feedback-enabled deployments require a deliberately reviewed activation transition; do not reset a live cursor or delete existing receipts, and do not use initialization to overwrite existing activation. No migration procedure is implemented by this candidate.

The dedicated private consumer ignores historical experiment and chat events. It processes one private event per poll alongside ordinary chat, using the existing durable lease protocol. Admission refusal has a terminal per-event receipt. A provider failure may leave uncertain effect; it is not automatically resent. Existing call and delivery ledgers do not guarantee upstream exactly-once. Feedback execution is sequential with chat, so a long call may temporarily affect chat admission readiness.

## Validation

Candidate source tested in isolation: ac3e25ba0c7880b19b7503175715406de21d4058. Eight feedback tests passed, including reversed provider order, structured transport with synthetic gateway responses, CLI activation fencing, private state and evidence boundaries, stale versions, durable receipts, no idle calls, and no blind retry. The immediately preceding candidate a198bc290ee8c38956e0b5f8066b921cd4ea4429 passed six feedback, four shared-state experiment and eighteen chat-related tests; the later source change adds two tests only.

No live model request, production configuration change, credential handling, production database migration, or service restart was performed. Production activation and an authorized real gateway integration test remain outstanding. Do not schedule automatic feedback or migrate another identity's data.

# Observation event admission

Last updated: 2026-12-03. Candidate; not deployed or enabled in production.

## Purpose and boundaries

Reuse the deployed private cognitive feedback queue. A trusted adapter can pass one persisted external observation event to the admission interface without making a model call or selecting a model itself. This is a minimal explicit event-to-feedback bridge, not a general-purpose cognitive scheduler. No historical scan, ordinary-chat trigger, periodic inference, or chaining of feedback completion events is installed.

The trusted operator supplies a JSON policy with exactly:
- `after_event`: non-negative private event-sequence boundary. Only original observation events after it may be admitted.
- `sources`: approved external source labels, one to sixteen.
- `target`: one existing approved mutable cognitive block.
- `principals`: one to four approved model principals, with distinct providers.
- `max_input_bytes`: bounded serialized feedback snapshot budget, 1–32768 bytes; not an input token estimate.
- `max_output_tokens`: 1–1024; all selected providers must already have an explicit configured output request budget no larger than this value. This does not guarantee a provider-side hard token cap.

The source event must refer to a first revision of an immutable `evidence.observation` in the same private AI database, with an approved external actor, matching revision provenance and current snapshot, and an existing approved read ID. Later duplicate events cannot turn history into a new observation. An observation ID is admitted at most once, even across concurrent calls or policy changes. A previous admission returns its receipt. Only an original event can initiate a new admission. This is a trusted-application provenance boundary, not cryptographic attestation of an actual physical observation.

The policy selects the least recently admitted eligible provider (deterministic name tie-break), not a model's permanent role. It does not rank intelligence, estimate semantic relevance, or guarantee chronological ordering across separately submitted observations. When a feedback request (including manual feedback) is unfinished or uncertain, a new observation returns deferred and is not queued. The adapter must explicitly resubmit a deferred observation when safe; there is no automatic retry. A failed or declined admitted request retains its one source slot.

The observation admission row, deterministic request key and feedback snapshot are committed in one private SQLite transaction. Existing feedback version checks, receipt ledger and live grant remain in force. The model sees only the selected state and observation, and can propose an update or no_change. It cannot schedule another model. Revocation of the existing feedback activation and shared grant remains unchanged; policy admission is not a separate authorization system.

## Trusted interface

`python -m synora.chat_worker --db CHAT_DB --config WORKER_JSON --feedback-observation EVENT_SEQ --observation-policy POLICY_JSON`

For existing shared providers include the normal `--allow-network --live-grant ...` parameters. These are the existing worker's activation-fenced parameters; this administrative command itself does not contact the gateway. Use `--feedback-status` with the returned feedback event sequence to read the existing execution receipt.

Neither the public chat nor model tools expose this command. Do not create a producer that generates evidence from model text, ordinary message contents, timers, or old history without a separately approved source design. The current production scope has no approved observation reads. This candidate cannot admit arbitrary new evidence IDs by source label alone. A real source adapter, durable deferred-event handling and controlled read-scope policy for future observations are still required before enabling autonomous admission.

## Validation

Source candidate 3311f0d2a5339c700eb12135e09eb54d13f9fb4e: Tencent job 56961659-c850-465e-8531-36a5d2ff7ff5 exited 0; seven admission tests, eight feedback tests and four shared-state tests passed. Review found an additional replay edge: a historical observation could be presented as a later duplicate block event before its first admission. Fixed by checking the original revision event.

Final source ef7b31e8f93df48b0863ce7d6bdd515653b42fb8: Tencent job 7c63a620-e5bb-464e-b470-13910bb5cd6c exited 0; eight admission tests and four chat-worker tests passed. The new tests cover original-event replay protection, six concurrent admissions, immutable observation provenance, source scope, budgets, uncertain delivery, model selection and actual activation-fenced CLI admission with nonexistent gateway sockets and no inference. The unchanged earlier feedback/shared-state tests were not repeated after the final narrow source change. Across the two runs, 24 distinct targeted tests passed; not a single 24-test run.

Both runs used isolated synthetic SQLite databases and mock responses. No production deployment, config change, model call, real observation intake, or private production data read/write occurred. The existing five services were active at the end of each run.

# Native cognition transport — owner review proposal

Status: proposed, not approved, not implemented, not deployed.
Baseline: integration/cognitive-feedback at e62296997e6a3e3e512c9871323bac07c2d7b557.
Decision scope: future supported native claim inference capability, not a way to
run the previously blocked maintenance operation.

## Existing contracts and actual gap

- synora/shared_model_gateway.py already restricts the local peer to the
  approved worker cgroup, checks a separately managed grant, reserves request
  IDs durably, refuses changed requests and pending/uncertain replay, and
  sanitizes returned data. Keep these controls.
- The supported decision envelopes are only synora_reply_v1:forced and
  synora_reply_v1:strict. Normal response cleaning requires a stop response.
  Neither route implements the native claim proposal envelope; merely changing
  a client model or enabling structured JSON cannot supply it.
- synora/claim_native_contract.py owns the exact closed
  synora_claim_proposal_v1:strict data envelope and proposal validation.
  Its function is not executable. The existing request builder fixes the
  output budget at 512 and input limit at 32768 bytes.
- synora/claim_native_application.py binds the entire request and original
  observation/admission/snapshot to the existing CallLedger. Inference returns
  a proposal, not write authority. ClaimChatIntake and VocabularyNativeReview
  already provide source, explicit approval and exact review digest checks.
- The tested Qwen role client supports ordinary JSON replies, not this
  DeepSeek native contract. Yuexi chat/memory APIs are distinct capabilities
  and must not be repurposed as a native transport.

## Decision for a future owner-approved implementation

The model-owning service should own a narrowly scoped, explicitly registered
capability for native claim proposals. Mio Core may expose task lifecycle
metadata using the existing authorization model; it should not become an
arbitrary model proxy. Do not add a public raw provider payload API or a second
cognition queue. Do not enable the capability as a side effect of installing
a client or granting normal chat access.

Before implementation, the service owner must approve the contract, trusted
caller identity, authorization lifetime, provider budget and audit policy.
Any provider credential handling stays in its existing owner boundary.
This proposal does not change peer checks, grant files, service launchers,
provider configuration, or access rights.

Conceptual lifecycle:

1. Existing intake admits one original human observation. A trusted worker
   binds its exact existing native request to the authorized admission.
2. An independently authorized model-owning capability accepts only that
   fixed operation, never arbitrary tool schemas, provider URLs, models,
   identity fields or unrelated private state.
3. Preserve durable idempotency and receipt binding at both existing
   boundaries; distinguish rejection before transmission, completed invalid
   output, and unknown provider outcome. A completed receipt is reusable
   only within its authorization boundary. Never resend pending/uncertain
   calls or extend an expired source. Missing usage remains unknown.
4. Return bounded proposal data and numeric usage; no credential, error body
   or unrelated private content. No tool execution, memory apply or automatic
   approval. Existing native decoder and vocabulary review remain authoritative.
5. Review/apply uses the existing exact approved review digest; publish
   outcome and let later chat read the resulting claim state.

## Acceptance gates (not executed in this proposal)

| Gate | Required evidence |
|---|---|
| Default disabled | Existing deployed reply paths unchanged; unregistered capability denied |
| Caller and grant | Unauthorized peer, expired/revoked source, wrong purpose, missing independent authorization denied |
| Fixed operation | Extra fields, arbitrary tools/model/endpoint and changed request refused |
| Isolation | Different identities and unrelated private contents cannot enter a request |
| Ledger | Duplicate completed request uses original receipt; pending/uncertain does not transmit again; restart preserves state |
| Return | Invalid/mixed/truncated tool output is not a valid proposal; bounded usage and result; no arbitrary error content |
| Approval | Inference cannot commit cognition; stale review digest and revoked source refuse apply |
| Deployment | Owner-approved release and rollback; independent test environment and no forced production maintenance |

First acceptance should use synthetic data, mock transport and the existing
tests, not the outstanding experiment. Real inference requires a separately
supported and authorized path, and a separately reviewed bounded acceptance
plan. No replay of past completed/uncertain calls. No special exception for
the outstanding experiment.

## Current blocker

The corrected maintenance submission was blocked by the execution tool.
This proposal does not authorize repeating it or reaching its effect through
another tool. No owner-side implementation or activation has been performed.
The original isolated source is subject to its existing TTL; the last observed
state was admitted with 1736 seconds remaining, zero native attempts, and
revision 1. That is historical evidence, not a current authorization.

Owner decision required: whether to commission a normal reviewed release
of a supported model-owner capability under the existing security controls.
If that capability cannot be approved, retain the existing working chat
system and experimental cognitive candidates without deploying the native
inference route.


## Frozen handoff inventory — 2026-12-04

Candidate code baseline de583d1625d96d74cd9436b7d51bf9f4b982ac13.
Production 5b5983bd remains separate and frozen. No release is approved
by this inventory.

Reuse the following rather than rebuilding:

| Component | Existing implementation |
|---|---|
| Observation provenance, queue and expiry | synora/claim_chat_intake.py, synora/chat_observation.py |
| Native request and fixed output decoder | synora/claim_native_contract.py |
| Local durable model admission | synora/claim_native_application.py, synora/calls.py |
| Vocabulary-aware approval and atomic application | synora/claim_vocabulary_review.py, synora/claim_application.py |
| Isolated context experiment | evals/one_pass_context.py |
| Detached contract check (not authorization) | synora/native_transport_contract_review.py |

Relevant test evidence is in docs/cognition-quality.md. The synthetic
intake, native review, scope, and fixed contract suites have passed
previous targeted runs; this does not qualify production transport or
authorize deployment. The real reply-to-intake experiment consumed
378 tokens and stopped before native inference.

Actual lifecycle readback 459dc33a-7327-4fb4-ad07-c6abb54e2026 exit0:
original task admitted, 906 seconds remaining at observation, source valid,
one completed room reply, no native attempt, revision 1. Do not extend
expiry, replay the original reply, or treat this historical report as a
current grant. No original task mutation this turn.

Full local regression job dd31ec6c-4d4e-40c6-bfd3-10374a9b98d3
succeeded/exit0, workspace /home/ubuntu/synora-candidate-regression.czLSy0,
62 test files parsed, approximately 49s overall, five formal services active.
The returned stderr is incomplete at the tail; exact pass/skip totals are
not available. Independent discovery-only job
418100ef-fa15-4c84-8617-1ef83e2c4f82 exit0 found 438 cases and zero
loader errors. Do not claim 438 individually passed tests from this receipt.
No real model calls or formal deployment.

Outstanding work is owner review of a supported native capability,
not further claim protocol development. The blocked maintenance operation
must not be repeated or circumvented. Preserve existing authorized
boundaries and do not enable a new route solely to perform that operation.
If no supported independently approved capability is available, leave
the experimental candidate undeployed and keep production operational.

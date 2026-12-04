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


## Model-owner source inventory and expired trial closure — 2026-12-04

The owner source is not present in the inspected public Yuexi Core main or
release-readiness trees, nor Mio Core main, integration/source-sync,
integration/yuexi-memory-contract, release-readiness or
snapshot/tencent-yuexi-20261201. The latter's source-only service.py
(blob 55d7225ad62f42407697aca6942b24dbf92e0aba) is a historical overlay,
not the current Synora gateway host.

Read-only source structure inventory d3cd5a5f-fb35-45ea-822d-ed9dde7317bf
succeeded/exit0. Current host server.py: 15104 bytes, 13 functions,
SHA256 78ad4043549fd8e6b81b270f8eacb65e94e5466517637e0d3582e74b79f83f55,
imports existing shared_model_gateway, known api and
_synora_envelope_complete symbols. Original launch.py: 984 bytes,
SHA256 934e1eba2d7de267a2104da69b165d814022828a6902bd75dadd90330317f485.
Both parse successfully, fingerprints match prior records, five services
active. This is source inventory only, not a completed disclosure/security
review. No raw host source, private configuration or credential values
exported; no upload of owner source. A reviewed source-only owner release
remains required. The public repository choice does not authorize publishing
production configuration or secrets.

Actual original isolated trial closure
1a03af6d-ed05-4674-a9d7-73f664892940 succeeded/exit0:
before admitted and expired, exactly one completed room-reply ledger,
no native-started marker. Existing drain_one terminated the original
expired intake; after expired, terminal true, revision 1, SQLite quick_check
ok, original call counts unchanged, no native attempt. No TTL extension,
reply replay or cognition write. This experimental task is finished
as expired, not a successful end-to-end native experiment. Future
authorized acceptance must use a fresh synthetic case; not revive this
task. No real API calls, production deployment or service changes.


## Owner source publication preflight — 2026-12-04

Actual read-only audit 795e8ef1-e9be-45ab-a762-703e888682e8 exit0:
both previously inventoried host files unchanged and not Git tracked in
their respective directories. Source-only AST string heuristic found
no matches to the common credential patterns, embedded URL authentication,
or email patterns checked. server.py: 11 host-path literals, one IPv4-like
literal, eight URL literals, four runtime-read calls. launch.py: two
host-path literals and one runtime-read call. Counts are not proof of
absence of secrets or permission to publish the complete source. No
literal values, actual configuration, environment, credentials, or
Git remotes were returned.

Structural audit dbb26206-2b4f-4029-8ff3-7691189e4dea exit0 confirmed
the host contains runtime reads/environment-dependent functions and
a guarded entrypoint, with no source body exported. Actual source-only
release is not complete. Do not publish a masked AST as runnable source,
claim that the audit is a full review, or use a source export as a way
to repeat previously blocked maintenance.

Actionable handoff: in the owner's supported development environment,
review the actual server.py and launch.py against the previously recorded
fingerprints, separate host-specific configuration from source, and
prepare a normal source-only review commit in Yuexi Core. Exclude real
settings files, runtime state, credential values and private data. Review
the diff before publication; retain original behavior and permissions.
No visibility change is required. The owner-side interface is still
not implemented or authorized for real calls. No further repeated
inventory or synthetic contract checks needed. The previous experiment
is terminal expired; future authorized tests require a new synthetic case.
No API calls or production modifications in this audit.

## Local baseline verification and owner source access — 2026-12-04

At integration/cognitive-feedback commit ea9dce83a303ddadbb3b60898b17f5d7003f1346,
`python -m unittest discover -s tests` ran 438 tests in 32.898 seconds and
reported OK in Codex Cloud with local sockets available. The suite uses
synthetic inputs and provider fixtures. It made no paid model calls.

The public Yuexi Core main and release-readiness checkouts contain the Site
worker and neither current Python host file. The owner-side source review
requires an authorized private development checkout or source-only review
copy of the current server.py and launch.py. Compare against the inventory
above before preparing a reviewed public source change. Production settings,
credentials and databases stay with the owner. No host source, runtime code,
permissions or production release changed during this verification.


## Architecture decision — independent client review (2026-12-04)

The owner agreed that recovering the old Yuexi host is not an architectural
requirement, and that replacement is preferable to maintaining an unnecessary
dependency. The Starport investigation is paused.

Source review at f383ac6b81ea54e1b0c0878c0a0581d264752d1e found an existing
independent owner-configured DeepSeek client in synora/model_setup.py.
It has private credential storage, owner identity checks, explicit network
opt-in, and a fixed ordinary chat endpoint. ExistingClientProvider accepts
only completed text responses and rejects tool calls. Neither establishes
support for strict native claim proposals. Qwen's existing ordinary response
adapter remains unchanged. NativeApplication already supplies request
binding, ledger and explicit review; no new cognition engine is needed.

Decision: retain these modules; remove old host source recovery from the
prerequisites for **offline Synora development**. For a future independently
reviewed release, compare a supported owner-configured independent client
against a normal model-owner capability release. Do not implement a second
credential store, transfer existing credentials, or weaken the native
contract to ordinary JSON. Existing shared production routes stay unchanged.

This decision is not approval for a new live transport. The earlier blocked
maintenance remains blocked and the original trial is terminal expired.
Any independently authorized future release needs a supported credential
owner configuration, explicit authorization for the new purpose, fixed
provider capability, bounded audit and usage, fresh synthetic acceptance,
and rollback review. No alternate route is to be used to achieve the earlier
blocked operation. No endpoint, provider invocation, permission change,
migration or deployment is implemented by this documentation update.

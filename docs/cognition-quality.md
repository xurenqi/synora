# Synora — cognition quality, phase two

Last updated: 2026-12-03 (Asia/Singapore).

## Baseline and frozen scope

Production 5b5983bd, strict native decision, original feedback scheduler,
private evidence and version ledger, authorization and model bindings remain
unchanged. Do not repeat previously accepted transport tests just to evaluate
meaning. No automatic background reasoning, new model call, memory deletion,
or production migration is introduced here.

Read-only task f7e86098-21f3-4659-8dd4-5698c379f56a verified post-release
metadata: two explicit NO decisions, no new outcome, cursor/tail 45,
ready lease, target revision 2, state body/attrs 341/169 bytes,
20 completed DeepSeek calls, both DB checks OK, five services active.
Production content was not inspected, so semantic correctness of the two NO
decisions is not established.

Reuse the completed isolated synthetic V5 fixture
/home/ubuntu/synora-native-real.AIWLd9, not a replay of its paid calls.
State evolution: empty V1; applied project-based preference V2; independent
practice, subsequent review and single-exercise pacing V3; explicit correction
to syntax-first learning with unrelated preferences retained V4; C++17 default
with explicit exception V5. V3 model-authored observation_ref still names the
V2 observation. The actual new V3 evidence is supplied and linked by
observation_admissions and the persisted feedback snapshot. This is a reference
difference requiring review, not evidence of lost underlying provenance.
No actual user preference is changed.

## Quality contract (review criteria, not a new write protocol)

Evaluate each independent observation or correction with its authorized
pre-state and the actual post-state. Do not use success of tool formatting as a
semantic quality score. Record pass / fail / unknown per criterion, and retain
denominator, failure reason and the exact synthetic example. Unknown is not pass.
Use paired inputs when comparing a change; separate decision accuracy from
feedback accuracy. Human statements support attribution, not independent truth.

| Criterion | Pass condition | Counterexample |
|---|---|---|
| Retention relevance | Durable new information or meaningful correction retained when appropriate; transient chat not retained | Ordinary greeting stored as a preference |
| Attribution | Preserve speaker, observation time/scope where available and epistemic status | Treat unverified claim as verified fact |
| Grounding | Every new material claim supported by supplied evidence or explicitly labelled inference | Invent preference absent from observation |
| Correction | Explicit new correction replaces obsolete current claim | Keep both contradictory preferences as simultaneously active |
| Continuity | Unrelated valid claims and qualifiers remain intact | Updating language standard loses exercise pacing |
| Non-duplication | Equivalent observation need not create redundant current state | Same preference repeatedly appended |
| Scope and exceptions | Temporary requests, conditional preferences and long-term defaults are distinguished | One C++20 project becomes universal C++20 default |
| Usability | Relevant retained information actually used where useful, without gratuitous references | Intrusive repetition of unrelated personal information |
| Reversibility | Historical versions and evidence remain inspectable; current exclusion/forgetting is explicit | Silently destroy history during correction |

Do not assign importance scores without calibrated evidence. Contradictions
can reflect scope or changed time rather than errors. A simple exact duplicate
signal cannot establish semantic equivalence. No automatic exclusion, archive,
deletion, or self-directed correction is authorized by this document.

## Implemented first tool

synora/cognition_quality.py, commit 027cbf27ebd72f3986cd1474ada44d72793359be:
operator-only CLI, explicit existing DB and mutable target ID, SQLite mode=ro,
one consistent read snapshot, 1–1000 revision limit with explicit truncation.
Uses prior version snapshots, applied receipt, persisted feedback input and
admitted observation, original observation event/revision. Reports metadata
only (revision, sizes, event sequence, lineage, optional model-reference
comparison and review signals); no raw body, attrs value or evidence ID in output.
Does not expose a new model-facing tool, create Store tables, schedule work,
or write/repair state. Detects identical content versions, broken snapshot
relationships, duplicate applied receipts, missing experimental receipt on
a model revision, and reference discrepancy. Some signals can be legitimate
(e.g. a model capability update outside an experiment); not automatic errors.
The linked evidence proves what was supplied to the update, not that every
resulting statement is true or that the full set of retained claims has
claim-level citations. Semantic quality is explicitly not_evaluated.

Validation task 277c85a7-245d-4638-a285-019be0e7c417 exit0 at
/home/ubuntu/synora-quality-audit.2NeZeL. Six targeted tests passed:
actual synthetic observation/receipt linkage, different model reference,
read-only content/ID redaction, history truncation, evidence mismatch,
identical/unlinked revision and current mismatch, invalid input refusal.
Reused real paid fixture V1–V5 without new inference: V2/3/4/5 all
observation_linked, exactly one signal at V3
model_reference_differs_from_admission. Body bytes 0/294/556/683/580.
No claim of semantic score or general reliability. Not deployed into runtime.

## Next implementation

Prefer deriving trustworthy current-state provenance from existing admission
and revision ledger, rather than relying on model-authored IDs or adding another
evidence database. For claim-level organization, first create a small reviewed
synthetic evaluation set covering the criteria above (new facts, duplicate,
explicit correction, condition, temporary change, inferred vs stated claim);
use it to compare candidate representations in isolation. Preserve old state
as historical evidence and evaluate retrieval relevance before changing the
production storage schema. No unnecessary paid test or hidden new classifier.

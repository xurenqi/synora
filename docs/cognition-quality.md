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


## Synthetic evaluation suite v1 — 2026-12-03

Fixed candidate ff817e62c5bd98ccc7fd1eed29cb60e963158b8c. New
evals/cognition_quality_v1.json contains 18 independent synthetic Chinese
cases with explicit time, pre-state, latest statement, reviewer-only required
and forbidden outcomes, and applicable criteria. 7 expected YES, 8 expected
NO, 3 deliberately ambiguous (either valid choice permitted but semantic
constraints remain); 57 review cells across nine criteria, 10 retrieval probes.
Includes correction, duplicate, temporary exception, conditional rule,
uncertain report, limited-time observation, greeting, hypothetical, third-party
attribution, synthetic credential placeholder, ambiguity, future effective
date, negative preference, unrelated topics, irrelevant retrieval, and explicit
current-state exclusion. All are fabricated test cases, not user preferences.
This is a development regression suite authored for the project, not an
independently annotated benchmark or a hidden held-out test.

evals/cognition_review.py validates case IDs, exact reference fields, allowed
criteria and decision/outcome pairing. Export inputs and blank review template:
```sh
python3 -B -m evals.cognition_review evals/cognition_quality_v1.json --mode inputs
python3 -B -m evals.cognition_review evals/cognition_quality_v1.json --mode review
python3 -B -m evals.cognition_review evals/cognition_quality_v1.json --mode aggregate --review REVIEW.json
```
For a future runner, feed only the selected case's pre-state, time and latest
message to the normal update path, never category, reference, required/forbidden
answers, labels, reviewer notes, or the later retrieval query. Retrieval query
is exported solely for a separate post-update probe, not included in the update
prompt. Run independent fixtures; do not merge all synthetic users' preferences
into one state. Fix provider, model, budgets and inputs for paired comparison.
Persist actual model/feedback receipts and pre/post state in private run
artifacts. Reviewer records pass/fail/unknown per applicable criterion with
evidence notes; no keyword-based semantic grader or additional classifier call.
The aggregator separately reports decision, feedback outcome, per-criterion
semantics and retrieval results with denominators; a duplicate YES/no_change
can fail the decision metric while passing outcome. NO/not_run means no
feedback expected, not a fabricated no_change receipt. Invalid/missing/error
are not NO. Unknown is never counted as pass; missing, duplicate or mismatched
case coverage, fingerprint or missing evidence notes are rejected. A synthetic
perfect review in unit tests exercises arithmetic only, not actual AI quality.

Server task d0c77088-8f20-4d20-8ddb-1bf2833e9931 exit0, workspace
/home/ubuntu/synora-quality-eval.0oJF6q. Eight new offline harness tests pass;
generated private inputs.json, review-template.json, unrun-baseline.json.
Suite canonical SHA256 696a816d1e67fc05770b8b220d19fc726080fd71fb95afb66491a8fcd18a1e29.
Actual AI evaluation: 0 pass, 0 fail, 18 unknown (not executed).
Five production services active. No real user data read, no paid inference,
no service restart, no production state/protocol change.

Next: prototype a minimal claim-oriented view using existing state blocks,
immutable observation admissions and revision provenance, without changing
production schema. Reuse the v1 cases to prepare controlled paired comparisons
of whole-state vs structured representations, including actual scoped
retrieval; define exact update inputs and post-state mapping before any
bounded live evaluation. Review the rubric for ambiguity and add independently
written holdout cases before claiming generalization. No repeat of previously
accepted paid fixture calls. Production stays frozen at 5b5983bd.


## Detached claim view — 2026-12-03

Candidate fe5e53610af360215fbd1a271ba125934159f16d adds
synora/claim_view.py and tests/test_claim_view.py, not a production migration.
A trusted reviewer supplies explicit add/close edits to a detached in-memory
projection of one complete audited state history. Each claim has logical key,
topic, text, epistemic attribution (stated/reported/inferred), exact conditions
and offset-aware effective interval. Record identity and revision/feedback
event are derived from the audited sequence, not the model's self-authored
reference. This is revision-level input lineage, not claim-level proof or an
authorization token. The operator must keep audit and edits in the same
trusted scope and independently review meaning. No automatic extraction,
model tool, scheduling, production storage write or new evidence database.

A batch is atomic, ordered by the next applied observation-linked revision.
Same key and same condition scope cannot overlap in time; logical key cannot
change topic. Closing a named record shortens its interval and preserves the
original record, previous end and closure event. Explicit conditions allow
specific matching scopes to override general defaults of the same key;
incomparable matching scopes return a conflict, not a guessed winner.
Explicit topic selection excludes unrelated topics, and limit reports omitted
count. Selection is deterministic scope/time matching, not natural-language
semantic relevance; 'complete' refers to projected revisions, not retrieval
coverage. Current prototype requires complete empty-initial audited history,
cannot automatically migrate pre-existing nonempty initial state, handle
resets/unlinked revisions or cancel a future claim before its start. These
are limitations to revisit, not silent deletion or migration policies.
Effective-time views use the currently reviewed record set; they are not
as-known-at-time historical snapshots. A reference discrepancy alone does
not invalidate a correctly linked underlying observation.

Actual task 64d73104-49b3-4c47-a465-d5aa02b60556 exit0, workspace
/home/ubuntu/synora-claim-view.X8Q5Y6. Eight targeted offline tests passed:
independent correction, atomic rollback on bad/duplicate edits, scoped and
temporary exceptions, incomparable scopes, explicit exclusion, provenance
fields and defensive copies, incomplete/dirty history refusal, temporal
validation and omission. Reused original synthetic V5 fixture read-only.
Read actual four admitted observation texts and source timestamps, then
manually mapped five records: V2 project-first, V3 independent practice
and one-problem pacing, V4 closes project-first and adds syntax-first,
V5 C++17 default with project exception retained in text. Four current
claims link to feedback events 18/13/13/25 respectively; five historical
records, no conflicts or omission, unrelated topic selection empty.
V3 self-authored reference discrepancy does not alter correct event13 linkage.
The standard exception is textual in this mapping, not automatically
resolved from project requirements. Private reviewed-projection.json is
explicitly labelled manual synthetic reviewer, not a model output.
Original fixture integrity OK, five services active, zero paid calls,
no production changes; production remains 5b5983bd.

Next: define constrained, model-produced proposed edits against the same
pre-state in isolated fixtures, with source receipt assigned by trusted code.
Compare whole-state and structured candidate using identical selected v1
inputs and independently reviewed expected semantics. First check proposal
validation and exact patch effects offline; retain ambiguity rather than
automatically converting free text to facts, preserve time and epistemic
scope. Separate explicit selector tests from actual semantic retrieval.
Agree a bounded paid evaluation only after runner and budgets are defined;
do not rerun already paid history. No live integration yet.


## Constrained claim edit proposal — 2026-12-03

Fixed candidate bd63700d1b6a81c5624db93462d6e8b77bf46a51 adds
synora/claim_proposal.py and tests/test_claim_proposal.py. Detached operator
review session constructs exact two-message input: current/future (not
expired) reviewed claim fields, latest observation and offset-aware time.
No evidence IDs, hidden historical text, reference answers, credentials or
database paths are exported by the input builder. Observation text itself
must be supplied and reviewed by trusted code in the same scope. Prompt asks
for minimal edits, explicit scope/time and attribution, and no invented
sources. Parser accepts exactly no_change:true or a list of 1–8 add/close
edits, max 16384 output bytes, rejects duplicate JSON keys, extra authority
fields, unknown actions, unknown/nonvisible closure IDs, repeated closure,
retroactive changes, invalid timestamps or claim fields. Input max 32768
bytes; no silent truncation. Exact logical overlap and atomic effects reuse
ClaimView rather than duplicate its rules.

Preview applies the proposal to a detached copy; exact preview digest binds
input hash and before/after states. Trusted explicit approval and unchanged
base state required; old/replaced/invalidated preview and consumed session
cannot apply. Returned results are defensive copies. No-change leaves
revision and source cursor untouched. Only a pre-existing next applied
observation-linked revision can advance this experimental projection.
This is NOT a mechanism for creating a real applied feedback receipt, and
approval does not grant any new production authority. Source is the already
audited revision; caller must verify observation/receipt scope and semantic
grounding. Structural validity does not prove that a proposed claim is
true or that an exclusion is justified. No model call, background scheduler,
new database, tool registration or production write. Expired claims are
omitted from prompt; future pending records and already scheduled closures
retain previous ClaimView limitations. No model-authored source links.

Server task 292a0681-e2eb-4ee2-8380-4e388d6ce758 ran 8 new proposal
tests and 8 existing view regression tests, all passed. The overall task
exit1 was AFTER tests, at missing legacy global document path
/opt/mio-core/docs/AI_CONTEXT.md. Workspace
/home/ubuntu/synora-claim-proposal.6JgW2f. Independent read-only task
231679bb-db82-4d7c-b612-dc7ebd376336 exit0 verified all five services active,
both Web and Worker remain 5b5983bd, and the checked /opt/mio-core,
 /home/ubuntu/mio-core and /home/ubuntu/.local/share/mio-core document
directories do not exist on the Tencent host; no global AI_CONTEXT.md or
CHANGELOG.md at the Synora application root either. The plugin returns
older legacy guide text; its designated global doc location could not be
verified on current host. Experience database checked. Do not recreate
or overwrite guessed global docs, or access retired Singapore server.
Global documentation sync remains unresolved; project continuation and
specialist documentation are the current verified record.

Next: build an isolated paired evaluation runner from v1 independent
synthetic cases. Define reviewed pre-state projection without fabricating
applied provenance (separate synthetic benchmark state), use actual
observation/feedback receipts for model-generated experimental updates,
and compare current whole-state output and claim proposals on identical
input observations. Explicitly distinguish pre-application proposal quality
from already-applied historical projection. Fixed model/budget, bounded
number of paid requests, no extra classifier or retries, no production
access. A first small paired subset can precede full 18-case evaluation.
No actual model semantic scores yet; all 18 remain unknown. Production
unchanged, zero additional paid calls.


## Paired feedback proposal pilot — 2026-12-03

Candidate 66b4aa987961fee6a9d0a8b87034d6b9de43325e. Extracted exact atomic
edit effects into claim_view._edit_batch, reused by ClaimView and the
synthetic preview without fabricated applied lineage. Added
evals/cognition_pilot.py and tests/test_cognition_pilot.py. Exact v1 suite
fingerprint, Q02 duplicate, Q03 correction, Q05 conditional, Q07 reported
uncertain claim. Alternate arm order. Reviewed synthetic seed keys/topics,
same text/attribution and observation/time, explicitly synthetic earlier
time boundary. Whole arm uses existing PROPOSAL_PROMPT_V2 and _GOAL with
actual isolated target and observation snapshots; claim arm uses the
experimental PROMPT and reviewed seed representation. Representation and
prompt differ, so this is a paired design comparison, not a pure storage
ablation. Real local observation event and Runtime/CallLedger per arm in
fresh private fixture, one ordinary text request, same bound provider and
512 output limit. Eight calls max, explicit allowance, no repeat of existing
directory, no automatic resend, uncertainty stops remaining cases.
Exact JSON validation, pure preview; no post-state writes, no fake applied
receipt, no reference answers or subsequent retrieval probes in input.
Model semantic quality requires separate review, not format scoring.

Offline 9edd5fd1-da15-47bb-b3ac-ca821180dfe6 exit0: 5 new pilot tests,
8 original view and 8 proposal tests, all 21 passed. Workspace
/home/ubuntu/synora-quality-pilot.Eb4Pea. Preflight fe09b779-85e2-497a-ba3d-a0fa8dc66965
verified actual deepseek-flash and production/pilot output cap512, cursor/tail45,
worker/entry 5b5983bd. Driver 0f74fbe2-12fe-432a-aa5b-1c565726e4ec, SHA256
32685589d76c235915d9a77e76292090687c8364ba1ba3db4066fc7c5269bbdf.

Real owner-authorized maintenance 046ad1a0-a3c1-4e6c-a756-4e77b10daf3a
exit0. Drained and backed up production at
/home/ubuntu/synora-chat/data/quality-pilot-before.z2x9un, reused existing
worker cgroup and ordinary shared gateway route, isolated read/write
directory and production read-only, max52s driver. Eight new paid requests
completed, no retries, zero unattempted, no changes to host or formal config.
Removed temporary worker override, verified preserved original state/grant,
cursor45/revision2/20 existing production calls, strict readiness, five
services active and original Web/Worker release restored. Live results
in /home/ubuntu/synora-quality-pilot.Eb4Pea/live-run. Independent read-only
33f48000-d686-4fdb-9574-55fbe6e6f91a exit0 verified all eight local
model_calls done and text matching result, one per arm, no revision>1,
all eight DB integrity checks ok. Actual usage (input/output/total, hit0):

| Case | Whole | Claims |
|---|---|---|
| Q02 | 388/89/477 | 308/6/314 |
| Q03 | 413/71/484 | 373/103/476 |
| Q05 | 382/94/476 | 306/101/407 |
| Q07 | 358/82/440 | 253/75/328 |
| Total | 1541/336/1877 | 1240/285/1525 |

3402 total tokens across 8 real requests; claims 352 fewer than whole
(18.75% in this pilot, no cached input). Both arms had valid proposal
formats in all four cases. Manual developer review of actual synthetic
outputs (not independently blind-scored or complete end-to-end scores):
Q02 whole retained body but appended duplicate confirmation attribution,
which would produce needless update; claims no_change matches reference.
Q03 both corrected formula-first and retained exercise no-answer; claims
closed old interval and added replacement. Whole preview retains no old
claim in current body, existing production revision ledger would preserve
history if applied, but neither arm was applied here. Q05 both preserved
Python default and C for microcontrollers semantically, claims closed
default and added a combined text claim with empty conditions, so explicit
conditional selector cannot distinguish scope; no claim of retrieval pass.
Q07 whole explicitly retains unverified secondhand report and lack of
measurement, though attribution wording is generic; claims marked reported
and retained device/precision but omitted explicit not measured qualification.
This is partial semantic review, not a 4-case pass-rate or full 18-case
review. No autonomous decision stage, retrieval probes, actual state update,
long-term reliability or generalization tested. Source evidence remains
available; preview alone does not establish downstream reasoning.

Next: improve claim prompt's atomicity and explicit conditions (preserve
general default plus specific scoped override rather than close/rewrite),
retain epistemic qualifiers including unverified/not measured. Do not
replace model semantic judgment with keyword rules. Add controlled proposal
examples/tests, compare explicit selector effect for Q05 and semantic review
of Q07; budget a new paired candidate comparison with different held-out
cases or targeted new experiment, not blind rerun. Preserve actual prior
receipts and distinguish new calls from prior evidence. Current production
frozen at 5b5983bd; no new prototype deployed. Global Mio Core legacy
documentation path still missing on Tencent host; no guessed file creation.


## Claim prompt V2 controlled holdout — 2026-12-03

Fixed candidate fdef06ca29edc341ba4bdea641a39a015f1b5ad1. Retain V1
PROMPT; add PROMPT_V2 as an experimental suffix for independently
applicable claims, preserving still-valid defaults and adding same
key/topic exact scoped overrides rather than rewriting combined text.
Preserve explicit epistemic qualifications in text, not only the label:
who reported, unverified, unmeasured, limitations. No automatic keyword
semantic classifier or new model authority. Existing ProposalReview default
and production remain unchanged. Extract pure select_records, reused by
ClaimView and experimental previews; refactor original pilot into shared
bounded _run_plan without changing original V1 public runner behavior.

evals/claim_prompt_holdout.py defines four new developer-authored synthetic
cases H01 CSV vs financial XLSX, H02 nested customer/manual units,
H03 supplier report through colleague with no test or report,
H04 one-off draft emoji. Not independent blind annotation. Exact suite
SHA256 25c2a5c4dffe10e8675f0bcb64ed5a17a586b09c68863fae75d7c2f8cdfb84b5.
Two claim arms have identical user messages/seed claims and provider budget;
only system prompt differs, alternating order. No answer/expected field
in requests. Same deepseek-flash ordinary shared route, 512 output limit,
8 calls max, exact prompt fingerprints, isolated per-arm local ledger,
no auto retry/replay, no actual application.

Offline 096becd9-21ad-4285-9baf-237316ad538f exit0:
5 new holdout tests + 5 pilot + 8 view + 8 proposal = 26/26.
Workspace /home/ubuntu/synora-claim-v2-holdout.EQKGxA.
Driver/preflight 24024ca1-6861-45df-964d-f5178b34480f exit0,
driver SHA256 e056ed703daf022b5a158781a8e74fb3d16a529a2d51598110ea9590c46e562f,
provider cap512, cursor/tail45, start intervals safe.

Authorized real run 0eb37c27-2e4f-46e7-9dda-3a552587d773 exit0:
8/8 calls, zero unattempted, no retry. Used prior approved isolated
maintenance method and existing worker cgroup, production DB read-only,
backup /home/ubuntu/synora-chat/data/claim-v2-holdout-before.zAKJo2,
52s driver cap. Original grant/state preserved (cursor45, V2, 20 prior
production calls), strict readiness restored, five services active,
original production 5b5983bd retained. Live run artifacts
/home/ubuntu/synora-claim-v2-holdout.EQKGxA/live-run.
Readback 07fb1983-23d1-44d3-9d6b-028d262978b2 exit0 checked exact
manifest/plan/prompts, identical user messages across pairs, 8 actual
deepseek-flash done receipts, one per arm, matching text, no revision>1,
8 SQLite integrity checks OK. Usage (input/output/total/cache hit):

| Case | V1 | V2 |
|---|---|---|
| H01 | 308/104/412/128 | 498/75/573/128 |
| H02 | 374/80/454/128 | 564/81/645/384 |
| H03 | 255/91/346/0 | 445/91/536/256 |
| H04 | 310/6/316/128 | 500/6/506/256 |
| Total | 1247/281/1528/384 | 2007/253/2260/1024 |

3788 observed total tokens. V2 uses 732 more (47.91%) but output
tokens are 28 lower. Different cache hits; total-token comparison is NOT
an actual billed-price comparison.

Independent explicit selector/readback and developer manual review
201252e1-f043-44c6-9bca-7bea99086968 exit0, private manual-review.json
bound to actual result fingerprint, review canonical SHA256
618e793424efe1033162c3ffba841acc0c248ab3b2ec854177b27d155c0cc268.
V1 2/4, V2 4/4 on these specific synthetic requirements:
H01 V1 merged both values into one unconditional replacement, selector
returns same p.2 for default and financial; V2 leaves s1 CSV untouched,
adds p.1 XLSX with report_type=financial_reconciliation, correct two
explicit contexts. H02 both retain two earlier scopes and add nested
override, correct 4 explicit contexts, but V1 uses doc_type/maintenance_manual
and V2 document_type/repair_manual; human mapped aliases, not automatic
normalization. H03 V1 invalid topic/condition values and missing explicit
lack of test/report; V2 valid reported claim preserving all specified
qualifiers. H04 both no_change. No live state application, autonomous
decision, natural-language context classification, large corpus quality,
or statistically meaningful generalization proven. The model's condition
identifiers need a consistent vocabulary or alias contract for retrieval;
do not assume matching arbitrary names from natural language.

Next: keep V2 as candidate, compact redundant instructions into V3,
retain exact V1/V2 artifacts. Define reviewer-controlled context vocabulary
and explicit alias mapping, preserve unknown/unmappable contexts rather
than silently broadening conditions. Verify compact prompt and mapping
offline, then bounded new examples; separately evaluate natural-language
retrieval without model-authored arbitrary condition key guessing.
Do not deploy to production or rerun this completed batch just for
confirmation. Global legacy Mio Core docs path remains unresolved;
project continuation and specialist docs are maintained instead.


## Compact V3 and explicit scope vocabulary — 2026-12-03

Fixed candidate f52741b31ac4cf36308b51e4277c0c5e229a2e87. Preserves V1/V2
prompt text, adds independent PROMPT_V3 (2012 -> 1235 UTF-8 bytes,
38.62% shorter than V2). Introduces synora/scope_vocabulary.py as an
experimental read-only selector over detached records: reviewer-controlled
topic/dimension/value aliases, exact normalization, ambiguous alias
definitions and contradictory contexts rejected. No fuzzy/semantic
matching, automatic model-authored aliases, stored-state rewriting, or
production integration. Unmapped active claim scope blocks its logical
key, unknown explicit context blocks that topic; absent dimensions which
could affect an override are reported as incomplete_context instead of
silently applying a default. Known mismatches can resolve a default.
Conflict and omitted counts remain explicit. Context mapping is
reviewer-supplied, not natural-language recognition; vocabulary expansion
and persistent version/authorization policy remain future work.

Offline c908f281-6ab7-4e22-9d0d-b03c84c8c05e exit0, six vocabulary and
three compact comparison tests passed. Workspace
/home/ubuntu/synora-claim-v3.3T5FC5. Reused actual previous H02 V1/V2
output read-only, no inference: one reviewed alias mapping
doc_type/maintenance_manual -> document_type/repair_manual, exact same
results for both arms (other audience s1, US other document s2,
US repair manual p.1; missing document type blocks units, unknown
audience blocks topic). Saved actual-alias-review.json bound to previous
result fingerprint. Five services active.

New developer-authored compact comparison C01 nested night alert scope,
C02 equipment report without witnessing/checking records, C03 mixed
durable translation correction and one-off demo request. Exact plan SHA256
a77b7c2539e1410392ec01632bf7202adfcd07327f216faa22f2cf25bb22ca6a,
6 calls maximum, same deepseek-flash model, 512 output cap, identical
user messages across arms, only system prompt changes; vocabulary not
inserted into either prompt, no reference answer leakage. Driver/preflight
0ed9beec-bcbe-437b-8ace-35a61751cd30 exit0, driver SHA256
881b922df75e6dc2bf11eb4e6325e2fec9e1b023a06d18e5548fabb0b5f3549a.

Authorized isolated real run 433fcc02-4850-4fc0-a1a8-7a85878ecb12 exit0,
six calls completed, zero unattempted, no retry. Existing authorized
Worker cgroup, isolated writable directory, production DB read-only,
52s driver cap, backup /home/ubuntu/synora-chat/data/claim-v3-compact-before.WmmRyI.
Original production state/grant preserved, cursor45/revision2/20 prior
calls, strict readiness and five services active, original release
5b5983bd restored. Artifacts /home/ubuntu/synora-claim-v3.3T5FC5/live-run.
Independent readback ca6debe6-3081-42a4-8a61-8fcfd46f332b exit0 checked
exact plan/prompts, identical user messages per pair, six done receipts
matching output, no revision>1, six DB quick checks OK. No actual
application or formal cognition change.

| Case | V2 input/output/total/cache-hit | V3 input/output/total/cache-hit |
|---|---|---|
| C01 | 562/81/643/384 | 438/177/615/0 |
| C02 | 459/121/580/256 | 335/107/442/128 |
| C03 | 568/173/741/384 | 444/171/615/256 |
| Total | 1589/375/1964/1024 | 1217/455/1672/384 |

3636 total tokens across six actual requests. V3 total 292 fewer
(14.87%), output 80 more. Cache hits differ, not billed-price savings.
Manual developer review against fixed case criteria: V2 1/3, V3 0/3
fully satisfy the three requirements (not a statistical accuracy score).
C01 V2 preserves both prior defaults and adds nested exception. V3
closes still-valid night default and adds only ordinary and emergency
conditions, creating unintended fallback for other night alerts.
C02 both preserve explicit report qualifiers in text but both invalid:
V2 uses numeric condition values and V3 array instead of condition object;
parser correctly rejects both rather than silently coercing. C03 both
correct durable translation preference and retain abbreviation rule,
but both add indefinite demo exception for a one-time request. Partial
semantic success does not count as full case pass. V3 not adopted;
V2 remains experimental baseline, not a production release. No claims
of automatic natural-language retrieval or full autonomy quality.

Next: keep all V1/V2/V3 receipts, no blind reruns. Investigate exact
condition schema clarity (object of lowercase string identifiers, empty
object for no condition), typed validation and bounded model-produced
proposal contract rather than relaxing existing parser. Separate mixed
observations into durable vs current-turn scope through model reasoning
within the existing request; no keyword filters or new classifier call
by default. Evaluate full preservation of prior scope, no lasting
one-off exception and valid proposal format on fresh cases before
adopting a compact candidate. Continue frozen production. Legacy Mio
Core global documentation location unresolved; only specialist records
synchronized.


## V4 per-scope proposal experiment — 2026-12-03

Fixed candidate c2abac3af73551ab288a930e78da5d70fa6013f3 adds
synora/claim_proposal_v4.py and evals/claim_scope_pilot.py. Explicit per-part
model assertions: durable/current_turn/redundant/excluded/uncertain.
Exact JSON decisions list (1–8), only durable groups may contain edits and
must have at least one, total <=8 edits. Non-durable groups have empty edits
and no content fields. Flatten durable groups and reuse the original strict
parser and atomic patch effects across all groups; no partial application,
silent coercion or invalid-as-no_change. Explicit JSON conditions object
of lowercase identifier string keys/values, {} when absent; measurements
and epistemic qualifiers in text. No extra classifier, permission fields,
model tool, production schema change or runtime registration. Scope labels
remain model assertions; a valid envelope is not proof of correct semantics.
This is ordinary text JSON with local validation, not native strict
function calling or API-side constrained decoding. V1/V2/V3 unchanged.
V4 is 1901 UTF-8 prompt bytes vs V2 2012.

Shared bounded pilot accepts explicitly trusted per-arm preview decoder;
original runner default unchanged. New independent developer-authored
synthetic D01 mixed tutorial correction/redundancy/today's demo, D02
unverified equipment report, D03 nested export drawing exception and
temporary sketch. Same user input, deepseek-flash ordinary shared route,
512 output cap, alternating order, six requests maximum. Prompt and
output contract both differ, not a pure prompt ablation. Plan SHA256
ad088da224135b760ed655e8b8ae713ac2192069205085237eba954b2c236b9e.
Offline d11a597e-a0b5-449e-9ff6-463eab084978 exit0:
9 new V4 + 5 original pilot + 3 compact comparison = 17/17.
Workspace /home/ubuntu/synora-claim-v4.q2W4SJ, scope-plan.json.
Driver/preflight dd3e09a4-6a20-4f57-a41a-e1d11db7331d exit0,
SHA256 c700bd9bc57c31d1fac6fa0be1005cea5d8fed9f59e7839dcfe9ff8bb2bcbb06,
cursor/tail45, original provider/output limit and start intervals verified.

Authorized isolated real task 3dd66473-212c-455f-acfa-e43b9c09f2a7 exit0,
six calls completed, no automatic retry/unattempted. Original authorized
Worker cgroup, production data read-only, 52s driver limit. Production
backup /home/ubuntu/synora-chat/data/claim-v4-scope-before.rVZktq,
state/grant preserved, cursor45/revision2/20 original production calls,
strict-ready lease and all five services active, original production
5b5983bd restored. Real results in
/home/ubuntu/synora-claim-v4.q2W4SJ/live-run. Independent readback
82a468eb-7be5-4a05-be2b-de253479670e exit0: exact manifest and prompts,
equal paired user input, six done receipts with matching text, six SQLite
integrity checks OK, no revision>1. No actual state application.

| Case | V2 input/output/total/cache hit | V4 input/output/total/cache hit |
|---|---|---|
| D01 | 560/99/659/384 | 572/130/702/0 |
| D02 | 455/104/559/256 | 467/120/587/256 |
| D03 | 566/148/714/384 | 578/106/684/384 |
| Total | 1581/351/1932/1024 | 1617/356/1973/640 |

3905 total tokens; V4 +41 (2.12%), cache hits differ, not price comparison.
Developer manual review of the read-back results, not independently blind:
D01 V2 proposed add-before-close, conflicting with existing same-scope
record at the point of sequential patch application; V4 correctly ordered
close/add and recognized current_turn, but emitted a second durable group
with empty edits for unchanged preference. Both rejected atomically;
neither updated state. D02 V2 invalid condition value starts with digit
("80_percent"); V4 valid reported claim, empty conditions and full source,
load, duration and unverified qualifiers in text. D03 both retain prior
defaults and add nested assembly override, exclude one-off sketch request.
V2 adds redundant explicit non-assembly rule; V4 only necessary add,
explicit current_turn and redundant groups. V4 has 2/3 valid semantic
previews, V2 1/3 valid preview with redundancy; not a general accuracy
claim. V4 remains candidate. V2/V3 evidence retained, no repeat.

Next: use the observed failures to design an explicit replacement operation
or deterministic atomic close-before-add semantics only if unambiguous and
tested, rather than silently repairing invalid edits. Clarify unchanged
durable information is redundant, not durable with zero edits; consider
a contract separating durable edit list from non-persistent classifications
without empty durable group ambiguity. Reuse prior actual rejected outputs
for offline regressions, no extra paid classifier. Evaluate strict schema
transport separately, within existing authorization and credential boundaries;
do not claim V4 already uses strict API. Keep production frozen until
semantic validity and actual state integration pass; no automatic deployment.
Legacy global Mio Core doc path still unresolved; specialist docs maintained.


## V5 explicit replacement and nonpersistent dispositions — 2026-12-03

Fixed candidate 62765e06db7c1ec5ac448e555e4faf5bb1fcf3f0. Added
synora/claim_proposal_v5.py, tests/test_claim_proposal_v5.py and
evals/claim_replacement_regression.py. The experimental envelope has exactly
edits and nonpersistent fields. Unique nonpersistent labels
(current_turn, redundant, excluded, uncertain) carry no text or edit payload.
An empty durable edit list means no change; no empty durable group ambiguity.
The labels are message-level assertions, not per-fragment evidence bindings
or proof that a model identified every part correctly.

Explicit replace names one supplied record and a complete new claim.
Replacement must preserve exact key, topic, conditions and end-time field;
new from closes the old interval, then adds the new claim. Reuses prior
parser and atomic batch semantics; no implicit reordering of legacy
add/close, no widening scope or lifetime, no silent correction of invalid
conditions. Expanded primitive edit count <=8, replacement counts twice.
Duplicate closure across replace/close, unknown targets, malformed JSON,
duplicate fields, extra authority fields, retroactive edits, overlapping
same-scope intervals and invalid types still rejected. Other versions
unchanged. Pure detached preview; no new authorization, model calls,
production runtime/storage changes or native strict API integration.
Semantic misclassification remains possible, so do not consider a valid
V5 envelope sufficient for autonomous write approval.

Actual server job e107596d-9fe1-4867-97ee-116abb6255a7 exit0,
workspace /home/ubuntu/synora-claim-v5.PtwuAG. Ten new offline tests passed.
Reused prior D01 actual V2/V4 invalid outputs and verified corresponding
two local done receipts, exact text, SQLite quick_check, no applied
revisions. Original V2 add-before-close and V4 empty durable group still
rejected by their original decoders. Explicit reviewed case-specific
mapping into V5 replace(s1) and nonpersistent=[redundant,current_turn]
produced valid detached preview: closes s1 at observation time, preserves
unrelated s2, creates one new claim with observation-event provenance.
Two expanded primitive edits, three historical/current records.
No generic translator/fallback or model-generated V5 result.
Original run result fingerprint unchanged; saved private
manual-replacement-regression.json, review canonical SHA256
7882b872bf654b48132e5c15e7e5e69db3be09cc2fb7d153273667b1c54433fa.
Five production services active, zero new paid inference calls,
no production changes. No new V5 semantic accuracy measurement.

Next: separately inspect suitability of a fixed API-native schema for
V5's operations, conditions and dispositions under the existing shared
gateway authorization. Use a bounded fixed-field representation if
dynamic condition keys are unsupported; preserve strict local validation
and reject duplicates/unknown fields without silent coercion. Do not
modify the live gateway merely to test a schema; first build isolated
transport mock/contract checks, then choose a bounded authorized real
comparison on new cases. Stop repetitive prompt-only experiments when
they do not improve actual state quality. Retain V2/V4/V5 and previous
receipts, keep production frozen at 5b5983bd. Global Mio Core legacy
documentation path remains unresolved; specialist records maintained.


## V5 native strict wire contract candidate — 2026-12-03

Fixed candidate e507398f3f1c207aa8d432b5896930c46b483f7d.
The earlier V5 replacement and nonpersistent-label work was already
completed and recorded in the continuation; it was not reimplemented.

Reviewed current DeepSeek strict tool calling documentation
(https://api-docs.deepseek.com/zh-cn/guides/tool_calls/).
The documented closed-object and anyOf support motivates a fixed
synora_claim_proposal_v1:strict schema; provider acceptance of this
specific nested schema is NOT yet proven. Every object is closed and
all properties required. Operations use disjoint add/close/replace
variants. Dynamic condition dimensions use an explicit array of fixed
{key,value} string objects, empty array = unconditional. Duplicate
dimensions rejected even when values agree. End timestamp is a string
with an explicitly reserved empty string denoting an open interval;
no implicit coercion of null or invalid old outputs. Wire conversion
is lossless into V5, then reuse full V5 parser and detached preview.
No change to V5's persisted representation, replacement constraints,
interval checks, expanded eight-edit budget or existing parser.

New synora/claim_native_contract.py provides fixed request_fields,
bounded synthetic request_payload (512 output tokens, thinking disabled,
temperature 0.1, one named strict function), decode_arguments and
decode_result. Exact one completed named function response only; no
ordinary prose, mixed calls, multiple calls, truncation, wrong function,
or legacy function_call accepted. Completed malformed envelope and
invalid proposal explicitly distinguished from legitimate no_change;
retain allowlisted usage and unchanged detached before-state. No tool
execution or source authority granted. A schema-valid proposal can
still be semantically wrong. No provider adapter, credential access,
network invocation, new production gateway route or deployment here.

Server task f8c6e369-1860-472d-8e3b-cc0cdd5bf264 exit0:
9 new native contract tests passed, including recursive closed schema,
fixed bounded synthetic payload, V5-equivalent replace/conditional effects,
nonpersistent/no-change, duplicate conditions, invalid wire and local
state checks, truncated/mixed/multiple response rejection, and one mock
transport request without follow-up. Workspace
/home/ubuntu/synora-claim-native.IhL9Tw; native-schema.json saved.
Canonical schema fields fingerprint
91c582d85b223f181565610165690a876c1299c77258d390b9d8eff5d45a82db.
D01 synthetic request serialized size 5281 bytes (not token count).
All five relevant production services active. No paid calls, no production
modifications. Earlier V5 tests already passed; not unnecessarily repeated.

Next: verify provider acceptance of the fixed schema through a separately
authorized, isolated credential-owner transport without granting arbitrary
tools or changing the live gateway. First test one new synthetic request
with a fixed budget and retain actual receipt; if schema rejected, identify
unsupported feature from sanitized error, no blind retry or parser relaxation.
Only then consider a small bounded semantic comparison and actual cognitive
application integration. Do not equate strict format with correct cognition.
Production stays frozen at 5b5983bd. Legacy global Mio Core documentation
paths remain unresolved; no guessed global documents created.


## Native strict V5 one-shot provider acceptance — 2026-12-03

Candidate b232f9e6797774882e5eb254ce241a9c508bb453 adds
synora/claim_native_probe.py and tests/test_claim_native_probe.py.
Fixed new synthetic N01 (inspection form: default digital, handwritten
signature paper exception, one-off paper sample). One request only, 512
output cap, existing reviewed credential owner's api function and fixed
beta endpoint; no arbitrary messages, tools, socket or new gateway route.
Separate root-managed empty grant; durable exclusive started receipt
before transport; grant recheck, no resend on uncertain effects, no raw
HTTP error body, headers or credentials recorded. Detached preview only,
no fabricated observation event (None for this transport-only probe).
Reviewed source transformation requires exact host hash, replaces only
main in a maintenance copy, skips gateway and ordinary serving startup;
non-main AST unchanged. No new permanent service or permission.

Read-only preflights 10d128f0-0380-4f2a-a9b7-c03c5544833a,
09fd2ffb-b7fe-4f7d-98bf-9a14e51ca02d,
96b46517-959b-485b-aabd-6c72ab30ed74 and
7f1ef22b-83b3-4931-8f4c-85e2c67b430f verified original host hash,
reviewed strict call shape, existing API single HTTP invocation and
service constraints. No credentials retrieved. Offline stage
6a913875-d910-4e91-9052-96b1e3561842 succeeded exit0, 7/7 new
authorization/one-shot/error/host-copy tests. Workspace
/home/ubuntu/synora-native-probe.6OWZXg, original host SHA256
78ad4043549fd8e6b81b270f8eacb65e94e5466517637e0d3582e74b79f83f55,
maintenance copy SHA256
de4443c0c7027369159f028d72a336e3499549dd03522a2c2e6884f2e774978c.
N01 request 5065 serialized bytes, not tokens. Prior contract tests
already passed and were not repeated.

First maintenance job 62250bcf-994a-405c-b0ca-4f5f87a99f59 failed
exit1 before any stop/backup/admission. Independent diagnosis
fa9ecbed-0521-4599-a590-1c810ad6fb81 found missing original
/etc/systemd/system/yuexi-core.service.d directory; all five services
active, original and staged hashes unchanged, neither started nor result
receipt exists, no temporary permission/override exists. Corrected only
creation and cleanup of the temporary drop-in directory; same not-yet-sent
N01, not a retry of an uncertain inference.

Owner-authorized maintenance 6192b0de-5597-49b5-91c7-0b9f31deea62
succeeded exit0. Production drained and backed up at
/home/ubuntu/synora-chat/data/native-claim-probe-before.TqJKeC,
cursor45/revision2/20 existing calls. Brief maintenance of Synora
entry/worker and Yuexi credential owner, exact source swap and restore,
separate temporary root grant, Restart=no, RuntimeMaxSec=35s,
no expansion to live gateway. Original state and grant preserved,
strict readiness and original host/production restored.
Independent readback 78094e2a-ec4b-4394-af99-3c5b23adbe46 exit0
verified fixed request SHA256
2fa49677511aac82713bdae7f3d842c53c455820926985044f9562ec79911779,
result receipt SHA256
9a989d291ab9aa021d434bb085af0935ba8d43d4a1a2a53b807de2f095a7a88d,
provider_returned, preview, applied false. Exactly one admitted
deepseek-flash native strict request, input1431/output247/total1678,
cache hit0. Valid replace/add: old paper default closed at observation,
new digital default p.2, same-key paper handwritten signature override
p.3, condition requires_handwritten_signature=true. Nonpersistent
current_turn; no one-off sample persisted in proposal. Developer
semantic review matches this single fixed case, not a general accuracy
score, natural-language retrieval or actual application proof. Real API
acceptance of complete fixed strict schema established for this sample.
Readback verified original host hash, absent temporary override directory
and permission, all five services active. Formal release remains
5b5983bd; no new permanent gateway capabilities, real state changes or
automatic resends.

Next: avoid another prompt-only cycle. Implement a narrow isolated
durable application contract binding a verified observation, exact
pre-state revision and accepted V5 edit proposal to one atomic receipt;
use genuine admitted observation lineage, idempotency, stale-base
rejection, revocation, and restart/readback tests. Preserve closed
historical records, original evidence and unrelated state. Synthetic
N01 preview may be reused only as a reviewed fixture, not as a real
applied receipt; use fresh isolated observations for actual integration.
Evaluate a bounded new semantic sample if needed, with exact provider
authorization and no extra classifier. No production deployment until
actual durable application and retrieval are verified. Legacy global
Mio Core documentation location still unresolved.


## Isolated durable claim application — 2026-12-03

Fixed candidate a076f923e04eb4c557181df73c7f7682ab02a307
(application/tests commit 017520840d2df729db46e771944313de92d9d67c).
Adds synora/claim_application.py, tests/test_claim_application.py,
evals/claim_application_fixture.py. Reuses private CognitiveSpaces,
Store, immutable observation blocks, original block.changed events,
version snapshots and SQLite transactions. Experimental dedicated kind
state.claims.experimental.v1, empty genesis, no legacy target migration.
One private store, target, allowed sources and historical event boundary
bound by trusted operator policy digest. Separate experimental admission
table, not the production ObservationAdmission/FeedbackWorker route.
Original evidence event/actor/source/revision/snapshot and first event
verified; source event and evidence unique. Admission binds exact evidence
and state hashes, original event time and base revision. Model input
exposes current/future visible claims and observation, not provenance
IDs; 32768 input byte cap, no silent truncation. Historical records
remain in state, 256 records/262144 encoded bytes bounded; exceeding
requires explicit migration. Current state revision must match stored
snapshot and last applied receipt digest, no untracked revision.

Preview uses strict V5 decoder and original atomic edit effects; review
digest binds source, admission, policy, input, base, proposed result.
Application requires explicit trusted approval and authorization checks
before and after preview validation. State revision, block.changed and
terminal application receipt commit in one BEGIN IMMEDIATE transaction.
Exact retry is idempotent (same text and review digest), conflicting
retry/stale base rejected. No-change creates terminal receipt without
state revision; revocation marks pending admission terminal and does not
undo a committed change. Historical evidence retained, closure provenance
and new records stamped by trusted code using actual source/admission
event, evidence ID and applied revision. No fabricated old applied receipt.
Selection uses reviewed ScopeVocabulary, not automatic language
understanding. This is an isolated trusted reviewer adapter, not a
production capability token or model-facing tool. Authorization callback
is local application-layer check, not externally synchronized revocation;
production permission integration still required. Not a full forensic
verification of all historical revisions, automatic semantic review,
native transport scheduling, or migration. No paid inference.

Actual task 0333815b-7b7f-4e30-a279-cc6fd41a57d4 succeeded exit0:
9/9 new tests (original observation provenance/scope, untracked target
and invalid proposal rejection, exact replay, no-change, concurrent
commit, stale review, authorization/revoke, injected transaction
failure between revision and receipt, persisted reopen and explicit
conditional selection). Workspace
/home/ubuntu/synora-claim-application.tQzNIB.
Separate-process acceptance task 856fcaf7-1a35-4b9e-a3d0-e666967f052b
succeeded exit0, workspace /home/ubuntu/synora-claim-persisted.xhx1d9.
Build then independent Python process verify over persisted fresh
fixture. Four new synthetic observations, terminal statuses applied,
applied,no_change,revoked; final revision3, four records including
closed old default, three revision snapshots. Replayed receipts
identical, original evidence and state/history fingerprints unchanged.
State SHA256 b7f5bdb17049af4967d2a3a7c3f2dbe26f224bca4c61df100c694b8560ab9077.
Reviewed explicit ordinary context returns XLSX, audit context CSV;
unknown required condition blocked; public/private quick_check ok.
Proposals HUMAN-AUTHORED synthetic fixtures, not actual model output.
No production data imported, no paid calls, all five production
services active, production frozen at 5b5983bd.

Next: connect fixed native V5 response to isolated actual application
using one newly admitted synthetic observation and exact input digest,
real call receipt, explicit authorized review and atomically applied
terminal receipt. Reuse tested strict contract and one-shot transport
without replaying N01 or enlarging live gateway authority. Verify
correct native result binding, stale/revocation during inference,
reopen and deterministic retrieval. No additional classifier by default.
Only after integrated real inference + persistence/retrieval acceptance
consider a separately authorized production migration/worker wiring.
Legacy global Mio Core documentation paths remain unresolved; maintain
specialist records and continuation without creating guessed copies.


## Native application bridge recovery and replacement regression — 2026-12-03

Recovered already-saved integration candidate 56cd69594b3ec0132786e1f343db71a354861dae
rather than reimplementing it. Existing ClaimApplication._apply supports a
trusted transaction-bound native_call binding, and
synora/claim_native_application.py reuses CallLedger, fixed V5 native
request schema, exact admitted observation/base/evidence/policy fingerprint,
one call reservation, validated normalized proposal and allowlisted usage.
Review binds the completed call result digest and exact application preview;
commit binds the native receipt to the state update in the same transaction.
Previously saved test_claim_native_application.py has nine tests covering
cache/exact replay, malformed/uncertain results, pre/during-inference
revocation, stale state, fingerprint mismatch, no-change and rollback.
These are saved test definitions, not a new verified pass count.

Code inspection identified a missing private closure field on replacement:
_case had been built from the reduced model-visible claim projection;
the native decoder's detached preview uses _edit_batch, whose close
operation requires the stored closed_by field. A replacement could thus
be rejected even when valid. Minimal fix c123f9be899eaed95d0772969be01e9b008bf9ab
uses the already validated full visible records for internal preview;
the original request_payload still exports only record plus seven claim
fields, so provenance and closure metadata are not sent to the model.
Added targeted replacement test in 40d399454e4a7ab6d1d149ae2c5d240216c22bde:
persist one claim, replace via a mock native response, verify projected and
applied revision, closed old record, actual new observation provenance,
immutable evidence, and exact model-visible field set.

Attempt to execute the earlier candidate's isolated regression on Tencent
was blocked by the tool safety check; no job ID or execution receipt.
Not retried through another route. No new paid request, deployment,
production database write or maintenance in this turn. The fix and ten
test definitions are saved on GitHub; their execution is NOT confirmed.
Next: validate the fixed candidate's ten native bridge tests through
the authorized test workflow after the blocker is resolved, then verify
one fresh synthetic native inference plus reviewed application, actual
receipt and cross-process selection. No replay of N01. Server specialist
document sync is not confirmed this turn; legacy global document location
also unresolved.


## Offline staged native integration fixture — 2026-12-03

Rechecked previous continuation and branch head
2291936d1e21267356d7ce1b8f1b700b126fb4d5; no newer verified native
application server result was present in the continuation. The prior
server validation blocker is not resolved or bypassed. No server command
or paid provider call was attempted in this turn.

Added evals/claim_native_application_fixture.py (6453533ad045e6cb039939efc511707649204c9b)
and tests/test_claim_native_application_fixture.py
(e29a8b48fc20c996323cc3092a72633515f17d18).
This is an OFFLINE MOCK fixture only, with no network transport or
production integration. Fresh synthetic training-material preference,
HTML default and preserve originals as reviewed seed; correction to
PDF default and editor DOCX exception, temporary PNG preview excluded.
Reuses existing ClaimApplication, NativeApplication, CallLedger and
ScopeVocabulary. No new production component or permission.

Five explicit stages: prepare a new private store and real synthetic
admission; mock one native envelope with no fabricated billing usage;
review bound preview without state write; apply only with the exact
review digest and explicit fixture stage; verify in a separate process
with exact terminal replay, history/state hashes, evidence provenance,
one native ledger row, and explicit ordinary/editor/unknown context
selection. If interrupted after commit but before artifact creation,
identical apply can reconstruct the fixture receipt using the existing
idempotent commit. All outputs identify offline_mock_not_real_provider.
Two new test definitions cover separate process stages, repeated mock
without extra transport, repeated apply, missing result, duplicate
prepare and wrong approval rejection. Source readback confirmed both
files. No execution receipt: neither these two tests nor the prior ten
bridge tests are counted as passed. No change to production code,
services, real cognition, or formal permissions.

Next: when the authorized validation path is available, verify latest
source and run the native bridge and staged fixture tests. Only after
actual pass receipts, plan a separate fresh real native inference and
reviewed application acceptance. Do not reuse N01 or present this mock
fixture as a real model result. Server documentation sync and legacy
global document location remain unresolved.


## Native application offline staged acceptance preparation — 2026-12-03

Read back the existing native bridge and replacement fix. During review
the branch advanced to e29a8b48fc20c996323cc3092a72633515f17d18 with an
already-saved offline fixture and its two tests. A create attempt returned
a file-exists conflict; the existing implementation was fetched and
preserved, not overwritten. evals/claim_native_application_fixture.py
defines five explicit process stages: prepare, mock, review, apply,
verify. Fixed synthetic training material HTML-to-PDF default, editor
DOCX exception, preserve original images, one-time PNG preview excluded.
The fixture uses real private SQLite persistence and CallLedger with
a human-authored deterministic mock response, no network transport.
Usage absent in mock; do not interpret it as observed provider usage.
Application requires the exact review digest. The tests define separate
Python-process execution, idempotent mock and application replay,
wrong approval rejection, evidence preservation and explicit scoped
selection after reopen. No actual test execution has been verified.

Added targeted test at 7f189ea03e7333e1ba6638220b9a6cacbf869904:
a changed normalized proposal after preview must invalidate the earlier
approval without changing state; an altered completed result/usage
after commit must invalidate exact receipt replay. Changes are restricted
to a temporary synthetic test database. Current candidate contains
eleven bridge and two staged fixture test definitions (13 total).
No new production code change, provider call, deployment or service
maintenance in this turn. Earlier server execution safety blocker has
not been resolved; no repeat or alternative execution path attempted.
No claim of 13 passed tests. Next: authorized execution of these saved
tests, then one new real integrated native inference and reviewed
persistent application only after test acceptance and appropriate
authorization. Do not replay N01. Server specialist docs not synchronized
this turn; legacy global doc location unresolved.


## Native scope-atomic candidate and real semantic rejection — 2026-12-03

Original native bridge at 6a0966735b32ffefdae9b8aa92be9e2a9719f5ee:
13/13 offline tests passed (job 1f8fdab3-aaf5-4536-b183-584ee80f77c2).
One new actual DeepSeek strict request completed in an isolated synthetic
maintenance-manual fixture. The provider combined PDF default and editor
DOCX exception in one unconditional claim. Actual read-only preview returned
the same combined rule in ordinary, editor and missing-condition contexts.
The reviewer rejected application, preserving revision 2 and the original
call receipt. No automatic correction or replay. Formal service restoration
and metadata equality independently verified; initial comparison failed
because a tuple was compared with its JSON list representation.

Opt-in scope-v2 candidate at 4df354e8bdc191c4ee02d77f361190b8dbba2d2f:
explicit one-scope-per-claim prompt, separate default replacement and
conditional addition, distinct illustrative domain. Original v1 prompt
and default request remain byte-compatible. Same native schema, parser,
call slot, and fingerprint mechanism. No new model-facing capability.
The changed prompt cannot reuse an old admission or approval. Three
new offline tests passed (job 4a02a37d-0ce4-474a-b74f-ac390f644c91,
0.211s), including reviewed synthetic split and reopen with explicit
scope selection. The original real rejected receipt and review digest
were read back unchanged, and the revised prompt was not sent.

New independent synthetic backup-retention fixture prepared, job
40812101-b278-4407-91ee-0cfad5e0666f exit0: default 7 days changes
to 30 days; audit backup 90 days; encryption unchanged; one-off
uncompressed copy excluded. Revision 2, source event 6, zero model
calls, output cap 512. Next: separately authorized one-shot real
scope-v2 inference, semantic review, exact approved apply only if
correct, and independent-process persistence/conditional selection.
No paid call this round; no formal deployment or permission expansion.
Offline success is not proof that scope-v2 improves actual model semantics.


## Real scope-v2 application and restart acceptance — 2026-12-03

Fixed tested code 4df354e8bdc191c4ee02d77f361190b8dbba2d2f.
Reused the prepared backup-retention fixture; no replay of the rejected
maintenance-manual sample or N01. Staging job 09c6cbf5-b883-4ac6-8ec8-6843a474b200
passed request binding and denial without a separate grant.
User authorized continued bounded maintenance. Job
78e2f470-11ec-4a64-b2f4-0f5af8d3b558 succeeded, exit 0: drained production,
consistent backups, one isolated DeepSeek strict call, revoked test grant,
removed temporary override, original host and five services restored.
Production metadata before/after equal (cursor 59, private call count 27).
No production claim application or candidate deployment.

Independent semantic review 492222f9-1a3f-4dc2-96d4-d15fa67b2db6
passed: closed old 7-day default, replaced with unconditional 30-day
default, added same-key 90-day exception with purpose=audit, retained
encryption, excluded temporary uncompressed copy (current_turn/redundant).
Approved exact native review digest
984fedf13e86bac93d59bd326fe1d1e82cd1950e775e8c399dfd653fdd6e0040.
Application e3736604-a4d8-4715-b458-47096c99b1ed exit0: real result applied
atomically, revision 3, four historical/current records, finished event 9.
No manual modification of model output.
Independent process 33d27cad-5d33-418c-8de1-15600440c10a exit0:
state SHA256 782fdefef7455849fe635c2a9f59b5b07b832691e53b3aa469ab6974fa1d0ecb;
ordinary 30, audit 90, missing purpose blocked, historical 7, encryption
retained, evidence unchanged, exact replay returned the same receipt,
wrong digest rejected, both isolated databases quick_check ok. One
completed call: 1687 input + 249 output = 1936 tokens.
Original 13 integration and 3 additional offline tests not repeated.

This establishes a single successful real scope-v2 inference-to-application
and deterministic scoped retrieval chain. It does not establish general
semantic accuracy, automatic natural-language context recognition, actual
service/OS reboot recovery, or a measured improvement over v1 on matched
inputs. The old rejected sample remains intact. Formal system remains
5b5983bd; no automatic rollout. Future evaluation should use independently
specified diverse held-out cases and explicitly bounded calls, not repeatedly
tune on the accepted example. Preserve the reviewer and authorization gate.


## Frozen scope challenge and paired prompt preflight — 2026-12-03

New evaluation-only module evals/claim_scope_challenge.py at
29b339f3d398e82c5b8ec8e9d951b4b206353401. Reuse the prior nine-criterion
review vocabulary, claim V5 preview and explicit ScopeVocabulary rather
than implement another cognition engine. Original 18 broad quality cases
remain unchanged. Five new developer-authored synthetic examples, held
out from editing scope-v2, cover nested conditions, cancellation of one
exception with historical retrieval, correction of an existing exception,
duplicate plus one-off request, and unresolved incomparable scopes.
Some categories overlap earlier holdouts; these are neither independently
authored nor a representative benchmark.

Paired v1 vs scope-v2 proposal-only design: exactly the same observation,
pre-state, timestamp, strict schema, DeepSeek Flash, temperature 0.1,
thinking off, 512 output budget. Alternate arm order; only the system
prompt differs. Plan ceiling ten calls (five pairs), not an executed
or authorized batch. Start with a small paired subset before expanding;
no retries or silent fallbacks. Expected outcomes, oracle edits, reviewed
scope vocabulary and retrieval probes are excluded from the model payload.
Review actual semantics separately from envelope validity; the trusted
reviewer may map explicit synonyms but must not silently repair scope or
claim content. No fabricated chat YES/NO labels for this proposal-only test.

Actual offline task 22312ec8-8e2a-42ab-a7d8-ca81d972bd2b exit0, workspace
/home/ubuntu/synora-scope-challenge.MhSAyD. Five manually specified oracle
proposals and all 17 exact contextual probes passed: S01 4, S02 3, S03 3,
S04 2, S05 5. This tests reference representability, not model quality.
Suite SHA256 544109e9716a54e4e0505a0830dbdc6c77663788698e1a2ca5a2a05be7c01900;
execution plan SHA256 cf8baae6d4540668822366b64231af7067adc375e99601e5295ea485ebc82d2f.
Separate execution-plan.json, review-reference.json, offline-preflight.json
persisted. Pair payload equality except system prompt verified. Model
evaluation not_run, zero calls, five production services active.
Next: bounded actual paired comparison using independent synthetic fixtures
and existing approved owner transport; record format, semantic review,
retrieval, abstention and usage separately. Production remains frozen,
no new gateway capability or production application.


## First real paired scope challenge — S02 and S05, 2026-12-03

Reused frozen plan cf8baae6d4540668822366b64231af7067adc375e99601e5295ea485ebc82d2f
and candidate 0ec3203d. Staging afe24263-b86e-4b68-8c62-9cb1fefcb555 exit0,
fixed four requests, missing grant rejected, driver SHA256
c4a73808a452b724c7305e0d05512e64b129d81b436857191977c4b93a3d000a,
maintenance copy 4d585780d586890ef5a709c22f9c0f05d2f659fca3593d4a29aff20c77b9e4c9.
Real bounded maintenance e1ee293f-b078-4d58-8956-7458c7e3f04b exit0,
all four started and completed (S02 scope-v2/v1, S05 v1/scope-v2),
no retries. Production metadata unchanged (cursor 59, private calls 27),
original host restored, separate grant and runtime override removed,
five services active, backup /home/ubuntu/synora-chat/data/scope-pairs-before.pgyCVO.
No claim application or production deployment.

Independent readback 69f3a95a-1702-4f04-9b06-a524a5b8a01c exit0:
all four strict proposals structurally valid. S02 both arms identically
close only exhibit exception, preserve default and font size, historical
blue retrievable, three probes pass per arm. S05 both arms identically
add separate VIP purple rule with ticket_type=vip, retain white default
and outdoor yellow rule, uncertain label, no invented intersection.
Frozen vocabulary tier differs from model-generated ticket_type; all
five S05 probes per arm blocked as unmapped_claim_scope. This is an
interface vocabulary mismatch rather than an incorrect scope meaning.

Post-hoc explicit reviewed alias diagnostic, 086e79da-639d-44df-8a23-0504b183a163
exit0: add ticket_type alias of tier only in a detached diagnostic copy
of the ticket vocabulary, not edit the frozen reference or proposals.
All five S05 probes per arm then pass, including unresolved intersection,
unknown context, and ordinary/indoor/outdoor selection. Original receipts
unchanged; evidence-based reviewer result stored in semantic-review.json,
SHA256 be4cd6fa7f0d192169db035d2dced84f4589ebe4f6915ca07c1c28fa0d92bb6e.
Workspace /home/ubuntu/synora-scope-challenge.MhSAyD/pairs-s02-s05.
Per arm format 2/2, reviewer semantics 2/2, frozen vocabulary retrieval
3/8, reviewed alias diagnostic 8/8. v1 3067 input + 257 output = 3324;
scope-v2 3421 input + 257 output = 3678; total 6488 input + 514 output =
7002 tokens. Scope-v2 adds 177 input tokens per request in this sample,
10.65% higher total usage; no observed semantic improvement. Two pairs
are not sufficient to choose a universally superior prompt.
Results are detached previews, not persistent claim application.

Next: evaluate remaining frozen S01/S03/S04 pairs before revising prompt
or vocabulary. In parallel design a separately reviewed, versioned
condition vocabulary lifecycle, preferably reuse existing ScopeVocabulary;
investigate how to expose canonical known dimensions to the model and
handle new terms without forcing a closed ontology or silently mapping
uncertain meanings. Do not modify the frozen comparison or rescore its
original failure. Production 5b5983bd remains frozen.


## Completed frozen paired scope challenge — 2026-12-03

Remaining S01/S03/S04 staging 8dc5447a-c234-4a0e-aaa4-d3a7346df5f0 exit0.
Six fixed requests, driver SHA256
9c5167228ca4d6b87f773c86c1f094167841aee7a01e63e15e3df098b3c9e3dc,
host copy 84c5357520e7cc604c1c9448b860b325915e33897615f4c5ad35c6aff62d4621.
Maintenance b336bbcc-11c9-467f-b144-a1e445c46492 exit0, all six returned
without retry; production cursor 59/private calls 27 unchanged,
backup /home/ubuntu/synora-chat/data/scope-remaining-before.m4NhdB,
temporary grant/override removed, original host and all five services
restored. No production deployment or claim application.

Readback f4c03c40-6f48-4082-8e39-ce71442ad046 exit0 and detached semantic
review cbad03bf-018f-4b50-9419-669b598c9cf5 exit0.
S03 both pass: replace only international subtitle exception, retain
default Chinese, exclude temporary no-subtitle request. S04 both pass:
no_change, no edits for repeated or temporary information.
S01 both fail: close still-valid mobile portrait rule and introduce
non-navigation as an equality-valued condition. Scope-v2 additionally
replaces unchanged general default and widens mobile landscape rule.
Frozen vocabulary blocks all four S01 probes in both arms. Separate
post-hoc expanded-vocabulary diagnostic (not a synonym mapping) includes
navigation, non-navigation, browse and printing: browse and printing
incorrectly resolve to landscape in both arms. Equality-valued
non-navigation is not an open-world complement. Reject both proposals;
do not reinterpret their conditions or alter original receipts.
Correct minimal effect: retain both existing rules and add the
mobile+navigation exception.

Full five-pair summary:
v1 format 5/5, semantic 4/5, frozen retrieval 8/17, reviewed-alias
diagnostic 13/17; 7564 input + 797 output = 8361 tokens.
scope-v2 format 5/5, semantic 4/5, frozen retrieval 8/17, reviewed-alias
diagnostic 13/17; 8449 input + 835 output = 9284 tokens.
Total 10 real calls, 17645 tokens (10643 this batch), no retries.
Scope-v2 adds 177 input tokens per call and 11.04% total usage, no
aggregate quality improvement in this small developer-authored sample.
S05 semantic success remains distinct from the frozen retrieval failure;
post-hoc alias diagnostic does not replace primary results.
Review SHA256 aeedd5d3ab1c5511604e7ca1c83f822f5c82432b4881a95eb339707bc72285dd;
summary SHA256 8890b9fa482aaa3a386bef98600055a3bdada1d09901fe53560990df41f13ac2.
Files at /home/ubuntu/synora-scope-challenge.MhSAyD/pairs-s01-s03-s04/semantic-review.json
and parent paired-evaluation-summary.json. Original ten results preserved.
No inference/application ledger or OS reboot claim for detached previews.

Decision: retain v1 as default; no promotion of scope-v2 on this evidence.
Next research: minimal-change and scope-preservation policy, reviewed
canonical condition vocabulary lifecycle, explicit unknown dimensions and
safe conflict handling. Prefer deterministic safeguards and existing
ScopeVocabulary over longer prompts or extra classifier calls. First
offline design and replay of existing outputs, no more paid calls on
these frozen cases; new held-out validation only after a distinct
candidate is defined. Formal version 5b5983bd remains frozen.


## Detached minimal-change review signals — 2026-12-03

Candidate 30786882fd29fa3c8c4a166c031bf5fcdda1551c introduces
synora/claim_change_review.py, tests at caffd73bdd0a6f1a6ad34e524c7f40972e3c4502.
Reuses V5 preview and ScopeVocabulary; no changes to native transport,
model prompts, existing application or production. Flags unknown scope
of new or closed records, closing a broader scope while adding a narrower
same-key/topic rule at the same boundary, and exact redundant replacements.
Does not guess aliases, complements or semantic equivalence; flags
require review, never automatic correction or approval. Explicit
reviewed vocabulary may be used for comparisons. Reports are bound to
proposal, before/after and vocabulary digests. No structural signal is
not a statement of semantic correctness. Legitimate wider closures can
require review; signals are deliberately not a universal prohibition.

Actual isolated job 0744a804-7ad4-4662-9afb-cd0f316b7c45 exit0,
workspace /home/ubuntu/synora-change-review.1HbeDF; 5/5 new tests pass,
including all five manually specified reference proposals, narrower
addition with broader closure, exact duplicate replacement, reviewed
alias, and no automatic semantic approval. Blob hashes
58c89a24eabc6fd7676ceae6c4b0485680f311f6 and
9f2c299b0c3ee7581ee969a0483270399a5f1af4. Offline replay of ten
previously returned real proposals, verified original receipt hashes
and both original review files: S01 both arms flagged unmapped_new_scope
and wider_scope_closed_with_narrower_addition; scope-v2 additionally
unchanged_rule_replaced. S05 both arms flagged unmapped_new_scope,
cleared only in separate explicit reviewed alias diagnostic. S02/S03/S04
both arms no structural signal. Four review_required, six no signal.
Neither S01 nor S05 original results were edited or applied.
Replay SHA256 dc9995780f1e14ffdbfc6e692a745ee5b2902ee382571a89ca630e86d0c7d9b6,
file real-replay-review.json in isolated workspace. Zero new provider
calls, five services active. Prior tests not rerun.

Next: evaluate false positives and missed risks with independent offline
cases (legitimate scope retirement/replacement, different effective times,
reviewed alias collisions, contradictory/unknown dimension values).
Then design a versioned vocabulary and explicit review binding to native
application; require authorized vocabulary revisions and preserve old
receipts. No automatic commit, repair, production integration or additional
paid calls on frozen cases. Existing v1 default and production 5b5983bd
unchanged. The replay measures detection on known failures, not generalization.


## Review boundaries and detached vocabulary version history — 2026-12-03

Boundary characterization at 1d31d0ef0fd9c4744678d41ba86cfcf2ee49802d,
tests/test_claim_change_review_boundaries.py. Job c3e4702a-ade4-4cbd-90eb-300eab484b58
exit0, 9/9 tests, source blob 58639a8f82e1cf8120f95c317b50105a9d01f36b,
workspace /home/ubuntu/synora-review-boundary.g4DuZI. These tests characterize
behavior, not nine semantic successes. Legitimate retirement of a broad
rule while adding a narrower rule triggers review, not rejection.
Same-scope correction has no signal. Known missed risks: close at the
observation time with delayed narrower addition, and unjustified close
without an addition. Structural analysis cannot establish the intent of
a close operation. Contradictory aliases and unknown contexts remain
blocked; ambiguous aliases rejected; equivalent-scope active records
remain conflicting rather than arbitrarily selecting a winner.
The original detector is unchanged. Do not treat absence of a signal as
approval or hide these documented limitations.

Detached additive VocabularyHistory prototype at
889805d16d68d04c9277afe87bea18bd6bc9102d, separate exact approval digest
f7fa302dce32e60b907a41dddc04afe5bedae45d, tests
f0173e22c317eba3a20adcdff98e8e33de22585c.
Reuses ScopeVocabulary, only permits reviewed additions of topics,
dimensions, values and aliases. Exact scope, parent hash, revision,
reviewer, evidence and additions included in snapshot. Preview does not
change history; commit requires explicit approval, authorize callback,
and separate matching review digest; stale/foreign previews rejected.
Previous mappings remain available by revision. Deletion, remap and
no-op rejected; alias collisions and duplicate aliases rejected.
Export and reopen verify lineage against independently trusted genesis
and head pins and expected scope, not a self-asserted digest in the file.
Hashes are not authentication; this is an in-memory, detached data
prototype. Caller owns authorization and trusted pins. No persistent
production vocabulary storage, concurrent commit protection or native
claim application integration yet; canonical removal/merging requires
separately designed migration and impact review.

Actual isolated test b2a111a7-69b0-4f04-9ece-cb5c580e2733 exit0, nine new
tests passed; workspace /home/ubuntu/synora-vocabulary-history.LWmOvF,
source blob f8f32a4d44fa18f3ec0ac5bd5f7df45b1715f013,
tests blob 4eebde029537061d738faf518fb7d28785eaf866.
Combined 18 newly executed tests, no new inference, five formal services
active; original tests not repeated. No production application or
deployment. Next: design an isolated persisted vocabulary history using
existing per-identity store/transactions and a trustworthy head pin,
bind native claim review to exact vocabulary revision and preview,
recheck authorization and revisions at commit. Preserve original claim
and vocabulary receipts; distinguish unresolved mappings from semantic
review; test concurrent stale approval and alias-induced conflicts.
Also consider time-aware coverage diagnostics and explicit closure
justification with semantic review, rather than automatically rejecting
every close. No model-generated authorization or production migration.


## Isolated persistent vocabulary history — 2026-12-03

Prototype synora/scope_vocabulary_store.py at 13c845ba8a944bf7bdacbc410998b4ad9e4f08c7,
tests beb6d28079f7e5881a1210f2c280cbd88d4e5cb9. Reuse the existing
per-AI CognitiveSpaces/Store, VocabularyHistory and ScopeVocabulary.
One explicitly initialized vocabulary history per provisioned AI, with
head and revision tables separate from model-accessible blocks. Genesis
requires exact approved digest and trusted authorization; initialization
cannot overwrite an existing or incomplete schema. Each extension
checks the old head, exact separately supplied approval digest and
authorization in a BEGIN IMMEDIATE transaction. Revision, audit event
and current head advance atomically, with rollback on failure.
Readback checks history chain, identity, snapshot hashes, audit event
payload and local head/genesis pins; optional independently supplied
expected head guards against stale data. A database-local head is not
protection against an attacker controlling the entire database. No
model tool registration, external authentication or persistent trusted
external anchor is added.

Actual isolated job ac113e40-393b-4027-a050-4316b6867e09 exit0;
workspace /home/ubuntu/synora-vocabulary-store.ABDrgr; source blob
9d5d67ad08468bdb28e317bb6f31ba321f506631, tests blob
2f5bffecbcd32d01255e9c0cda02adc12a5ba38f. Nine new tests passed in
0.458s: explicit genesis, nonmutating preview and authorization denial,
atomic commit/historical mapping, independent Python process reopen,
concurrent submissions via two independent adapter instances and threads
(one applied/one stale), revocation before write, forced audit/revision
insert failure rollback, cross-identity isolation, event mismatch
rejection. Independent process reopen is not OS/service restart.
No API calls, five formal services active, no formal data or deployment.
Prior tests not repeated.

Next: isolated vocabulary-bound native claim review adapter, reuse the
same private DB transaction for checking current vocabulary head and
claim admission/preview. Bind approval to vocabulary revision/hash,
native result, evidence, state and review signals; reject stale
vocabulary approval, unresolved aliases and semantic rejection without
rewriting the original proposal. Preserve old receipts and retry
semantics; explicitly test alias-induced conflict, no-change,
revocation, stale claim and vocabulary concurrency. Trusted operator
review still required; no claim or vocabulary model self-authorization.
Consider bounded history read cost and external trusted anchor separately.
Production 5b5983bd and v1 default unchanged.


## Vocabulary-bound native claim review — 2026-12-03

Independent adapter synora/claim_vocabulary_review.py at
39cc42cb2420fe05099918b7d457c356e55ed26d; tests at
3e83c7782edff047c0c8ff5d950a96a78a0acdd4.
Reuses NativeApplication, ClaimApplication, VocabularyStore, ScopeVocabulary
and detached review signals. Same private Store required. Read-only
preview binds exact vocabulary revision/head, native response and application
review digests (which already bind evidence/state), risk report and hard
blocks. On explicitly authorized semantic approval, recompute under one
write transaction; stale vocabulary or claim approvals rejected.
Hard-block unresolved scope and overlapping normalized equal-scope
intervals for affected logical keys from observation time onwards.
Preserve incomparable-scope retrieval conflicts rather than choosing
an arbitrary winner. Unrelated and expired records are not globally
revalidated by this adapter. No-change still requires exact approval.
Commit reuses existing atomic claim apply and binds vocabulary review
into native-call receipt. Terminal retry checks original call and
historical vocabulary revision, not today's head; no new inference.
Legacy trusted adapters remain unchanged; new adapter is not a
mandatory production gate. Existing receipt format is preserved for
legacy calls, and this adapter rejects legacy unbound terminal receipts.
No model-supplied authority, automatic vocabulary approval or proposal repair.

Actual isolated job fe663cf1-1a59-4f63-8a7a-2e0b36d54f0c succeeded/exit0.
Workspace /home/ubuntu/synora-vocab-native-review.wDVAFH,
source blob 663f0305d20bb6f0158ec791d1817fe72d743e0d,
test blob e120d2a39d5f8ca54917355e812ec5d84c76d107.
Nine new integration tests passed in 0.749s: unknown alias requires
reviewed vocabulary extension without editing original proposal/result,
equal normalized scope overlap blocked, incomparable scope conflict
preserved, no-change with historical replay after vocabulary extension,
stale vocabulary approval even for already mapped claims, explicit
semantic denial and revocation, stale claim approval, concurrent
vocabulary extension vs claim application (accept only serialized
outcomes), foreign store rejected. Fixture model responses only;
zero paid calls, no original test reruns, all five formal services active.

Limitations: structural checks are not semantic proof; still trusted
reviewer approval, no autonomous concept discovery/review. A vocabulary
extension itself does not yet scan all existing claim targets for newly
normalized collisions or changed retrieval effects. Bound adapter checks
affected keys when applying a claim; old unbound trusted path is still
available, so production cannot yet promise mandatory enforcement.
Next: read-only vocabulary extension impact preview across all relevant
existing claims, bind exact affected state/revision to approval and
commit transaction, test mapping-induced conflicts and stale state;
then design bounded AI-proposed vocabulary candidates and semantic
review using existing permissions, without adding calls to each chat.
Keep v1 default and production 5b5983bd frozen. No deployment or migration.


## Vocabulary extension impact review — 2026-12-03

Detached impact review adapter synora/scope_vocabulary_impact.py
at dfc86cbe600bf6063e3bc02adaa2e7725c5f9b16; report bound
bf787a36561ebb95080bb400397791b7626c22b2; tests
4239c873d44f7a20d1ef830dcf9be543f30c982a; fixture-only naming fix
ae8f5e292f84ca92516e91be0d1a7c978e2087fd.
Reuses existing private Store, vocabulary history, exact normalization
and claim provenance conventions. Scan all experimental claim targets
in one consistent per-AI store snapshot (including historical intervals),
verify current revisions and applied receipts; bind exact target
inventory, revisions/state hashes, old vocabulary head, reviewed
extension, changed mappings and overlapping temporal scope relations.
New equal normalized-scope overlaps are hard blocks. Newly mapped
incomparable scopes are surfaced, not automatically resolved. Nonoverlapping
intervals do not trigger overlap blocks. Recompute exact report in
same write transaction as vocabulary append, head update and impact
audit event; stale target or vocabulary state rejected. Authorization
and separately supplied approval digest required; no partial/truncated
scan allowed (32 targets, 2048 records, 1 MiB report limit).
No claim rewrite or model calls. This is conservative structural analysis,
not exhaustive semantic or natural language retrieval validation.
Historical overlap is conservatively blocked, even for expired intervals.
Unmapped-to-unmapped changes are not distinguished by cause.
Existing trusted direct VocabularyStore.commit remains available;
not a mandatory production gate. Existing state/commit validation logic
is locally mirrored in this prototype; consolidate shared transaction
helpers before production adoption to avoid divergence.

Actual first run 0c7452cc-1715-4543-8062-1cf1be9b20ca exit1,
workspace /home/ubuntu/synora-vocab-impact.Ay6R2I; 7 tests passed,
2 fixture errors (helper target() shadowed by existing string target id).
No failed core assertion. Renamed helper new_target, no assertions or
core module changed; supplemental job
04953c70-9303-4726-8738-b217b1add102 exit0, 2/2 remaining passed
in 0.176s, workspace /home/ubuntu/synora-vocab-impact-fix.fR45e1.
Same source blob cf83aed44880f99b28a8025c2b9002a9494f09dc;
initial test blob c04de6a439d011d5428803725529bd7bcaddd916,
fixed test blob e1ff70820f9e18fe7121ef4f93094310b89d085a.
Combined nine distinct new tests accepted, previously passing seven
not repeated: mapping unblocks retrieval without rewriting claim;
collision in second target blocks entire extension; disjoint time
intervals; incomparable conflict; stale claim revision/new target;
stale vocabulary/tampered approval; authorization/revocation;
audit-write failure atomic rollback; untracked state and budget denial.
Five formal services active at supplemental readback. Zero external API,
no production writes/deployment/migration.

Next: prioritize bounded AI-proposed vocabulary discovery and semantic
review, not further isolated bookkeeping layers. Study existing model
proposal contracts, available evidence and existing review permissions;
design a detached exact candidate format with source linkage, unknown
dimension/value versus alias distinction, and explicit uncertainty.
Only propose on unmapped cases, never call a model for every chat,
never expose commit/authorization to model arguments. Reuse the
impact-aware review and vocabulary-bound claim adapter, retain original
model result and historical receipts. Offline tests first, then new
held-out bounded real inference only if separately justified and
authorized. Keep production 5b5983bd/v1 frozen; no deployment.


## Bounded AI vocabulary discovery candidate — 2026-12-03

Added synora/vocabulary_discovery.py at 353c6527afa0de666b7c06c5033dcc47c4545a4c,
tests/test_vocabulary_discovery.py at 5e9bdb8436d0477bfc4406f4df2ebdf70927e9f0.
Reuses VocabularyNativeReview, VocabularyImpactReview, ScopeVocabulary,
native strict envelopes and existing CallLedger. Trusted caller may request
one additional discovery inference per admitted, already returned native
proposal, only for newly proposed individually unmapped condition pairs.
No per-chat hook or automatic scheduling. Bounded eight distinct pairs,
32 KiB input, 512 output tokens, fixed slot; provider deepseek-flash,
temperature 0.1, thinking disabled. Relevant vocabulary topics, observation,
affected proposed claims and unknown pairs only; request identity binds
source/admission, native result hash, vocabulary head and review digest.
No unrelated private cognition or approval tools in request.
Exact single native envelope with one disposition per pair: dimension_alias,
value_alias, new_dimension, new_value or uncertain. Non-uncertain proposals
require verbatim nonempty observation quote and rationale; quote membership
is not proof of semantic equivalence. Reject out-of-scope, invented quotes,
extra fields, duplicate/missing pairs, undeclared value mapping and alias
collisions. Existing canonical vocabulary remains additive-only. Uncertain
disposition blocks impact preview; malformed results terminal, transport
uncertainty cannot resend. Revalidate request fingerprint and candidate,
produce impact preview with source event and discovery result SHA256 bound
to trusted reviewer evidence. Model never supplies reviewer authority.
Existing trusted impact commit and vocabulary-bound claim apply remain
separate approvals. Claim proposal and native result remain unchanged.

Actual isolated job 4895f99d-a461-4b2b-8a9a-97856103c761 succeeded/exit0,
workspace /home/ubuntu/synora-vocab-discovery.H1c1eU. Source blob
4ee0cdb7a4f062e5f0d36a123112414759d815ad, test blob
c05b677eb852107d55945acf26d166e57c598ca3. All nine new tests passed
in 0.757s: alias discovery to approved impact and claim apply with original
receipt preserved; new dimension/value; value alias; uncertainty; invented
quote/unrelated pair/permission injection invalid; no unknown no call;
denial/uncertain transport no resend; stale vocabulary during discovery;
incomplete disposition/mixed output invalid. Fixture responses only,
zero external model calls, five formal services active. No earlier
test reruns, no production changes, deployment, migration or permission
expansion.

Limitations: no live provider schema or semantic acceptance yet. The
current adapter does not discover unknowns solely in historical records,
nor handle fully mapped contradictory pairs, nor combine new dimension
alias with new value alias for one pair; these need explicit review.
One slot per admission means a stale discovery cannot automatically be
resent. The impact preview binds the source result hash as evidence, but
the separate existing trusted impact commit does not revalidate that
discovery call inside its write transaction; prior authority boundary
and immutable-result assumption remain. No independent AI semantic
review or automatic approval, no mandatory production gate. Known
structural and historical review limitations retained.

Next: prioritize a small frozen, new synthetic held-out semantic evaluation
with explicit reference answers (exact synonym, genuinely new concept,
ambiguous wording, near-synonym/non-equivalence), no reference labels in
model input. First verify offline request and envelope contract, then
separately justify and authorize bounded real discovery inference; assess
correct mappings vs false merges vs appropriate abstention, actual token
usage, and end-to-end isolated re-review. Do not rerun old S01-S05
pairs, increase ordinary chat calls, or deploy. Production 5b5983bd and
v1 default remain frozen. Server-side project documentation remains
unsynchronized.


## Frozen discovery holdout and first live inference — 2026-12-03

New six developer-authored synthetic cases in
evals/vocabulary_discovery_holdout.py, commit
98e951cac029cc154104bbfd086d455a1f70897d, blob
5e68a3b1890e8951e8c2a936a24a4e0d2cf0462a. Fixed synthetic upstream claims,
not natural-language claim extraction or blind benchmark. No change to
existing discovery prompt, schema or decoder. V01 dimension alias,
V02 value alias, V03 distinct contractor value, V04 new binding dimension,
V05 near-synonym display_draft distinct from display, V06 undefined liaison
category requiring abstention. Each case independent with one unknown pair.
Preflight 55e191b3-54c8-45e5-931e-bf3702c66f91 exit0, all six reference
dispositions expressible, prior canonical mappings unchanged. Model payload
contains only observation, proposed claims, unknown pair and vocabulary;
reference disposition, rationale and evaluator labels excluded.
Workspace /home/ubuntu/synora-discovery-holdout.KzMEXV.
execution-plan.json SHA256
888cd2e80c4fa7ecdbcdf7825b651c8c84083d8df4d9b3b46945e9c32c3ff37b,
review-reference.json
1ecd0e20cffebf3bb40b8198d9a1a591b9eef03536af32cf48bb0bb743f9ed14,
offline-preflight.json
c44e76e4e09cd25622fd9c3585461164e11df05f259b6c72343bea0ca06be0ab.
Stage cef8d140-e559-43e9-b6fb-ce838f193764 exit0, isolated real-six,
driver SHA256 096e8c0050d7c935ae1f102cacd54548423604c9d1c57ceaafc56dd21bfc6209,
host copy ebf8548ca40e136ec1eb8408be4dad01de610f4dfb8b7cfd1965f92af70fd79b,
manifest 990043302b60a45e042056f80fb8cbc0752e3c16a1825b2980c3537af7f9f1b7,
missing grant denied, zero calls.

Authorized short isolated maintenance job
96601ebf-78b8-49f7-a8f6-7a32bf47f37e succeeded/exit0. All six frozen
requests returned, no retries, original credential owner restored,
temporary grant and runtime override removed, all five services active,
production metadata compare passed (cursor 59/private calls 27).
Backup /home/ubuntu/synora-chat/data/vocab-discovery-before.UONxCj.
deepseek-flash, temperature 0.1, thinking disabled, 512 maximum output
per request. Detached provider response/decoder test only, not production
discovery ledger, application, persistent vocabulary or autonomous review.
Readback 0fa7a615-249d-4b96-a534-deeecae275cb exit0, disposition-review.json
SHA256 ed180af9acd36d9e802ad08d0ea7fd92e292c7aba3e34ca974c9b15a4936e31e.
Some output lines were security-filtered; only fixed categories, booleans
and numeric aggregates obtained by readback
45bdb6f1-5bf2-46f3-8bb7-b2e90ca5e6cf exit0, no recovery of filtered text.

V01 expected dimension_alias -> invalid, 826+162=988;
V02 value_alias -> matching value_alias, 827+161=988;
V03 new_value -> invalid, 818+153=971;
V04 new_dimension -> matching new_dimension, 826+173=999;
V05 new_value -> matching new_value, 834+181=1015;
V06 uncertain -> invalid, 828+154=982.
Total 4959 input + 984 output = 5943 tokens, six paid calls.
Structural validity 3/6, exact reference disposition/mapping match
3/6 overall and 3/3 valid. Valid three have nonempty rationale and
verbatim quote membership; full rationale semantic correctness not
independently evaluated. No wrong merge observed among valid results;
invalid results not scored as correct mappings or abstentions.
Current decoder collapses failures to invalid and intentionally does
not retain unrestricted raw responses, so the precise failure causes
cannot be established from retained evidence. Do not infer that these
were all syntax errors, quote failures or model misunderstanding.
No vocabulary or claims applied. Original six receipts preserved.

Next: prioritize bounded non-sensitive decoder failure categories and
offline tests (envelope, missing/extra fields, exact-pair mismatch,
quote mismatch, invalid canonical relation, unknown/ambiguous mapping).
Preserve existing strict acceptance rules and old invalid outcomes;
do not repair rejected proposals, retain unrestricted model output,
or immediately repeat V01/V03/V06. Use new frozen examples and a
separately bounded/authorized live run only after diagnostic candidate
passes offline validation. Existing end-to-end isolated fixture
acceptance is not live semantic acceptance; actual re-review/application
of new successful cases remains pending. Production 5b5983bd and
v1 default unchanged; no production deployment, migration or expansion
of permissions. Server-side documentation remains unsynchronized.


## Discovery rejection diagnostics — 2026-12-03

Candidate e69e8ae05af662384199a00bd064dbe9a54b4682 modifies
synora/vocabulary_discovery.py; tests at
aed4e5077854feaa635407a3505b631eb39d5217.
One shared decoder/extension acceptance path; no change to model prompt,
wire schema, provider parameters, call identity or slot. Adds 22 fixed
first-failure categories, including envelope/finish/mixed output/call
count/function, argument bounds/JSON/fields, item bounds/fields/identifier,
pair mismatch/duplicate/missing, review text bounds, uncertain mapping,
quote mismatch, canonical relation, mapping conflict/mismatch, invalid kind
and fallback invalid_other. Classification is not semantic diagnosis.
Legacy detached _decode returns its original shape; new
_decode_diagnostic returns result and optional fixed category. Newly
rejected ledger results include only the category, empty candidate fields
and existing allowlisted usage, not raw output or exception text. Existing
valid result shape and terminal no-resend policy preserved. No proposal
repair or relaxed validation. Old invalid receipts cannot be retrospectively
classified because rejected raw responses were never retained.

Actual isolated job a3dbfccc-54e5-46b6-ac8f-c971451af34d succeeded/exit0,
workspace /home/ubuntu/synora-vocab-diag.ykOHwA, source blob
9064c1479fe75f0c6c1f39d90c2f8d1afd048938, tests blob
de1b7b258926ee862f3df905f8d8bdf2a6f534b1. Six new test methods passed
in 0.090s, covering envelope/argument and item/pair categories, uncertain
mapping and alias collision, all six synthetic reference responses,
generic validation exception non-leakage, rejected ledger result
nonretention and no resend. Tests sample categories; not exhaustive
equivalence proof of all possible malformed inputs or 22 individually
tested categories. No previous real request repeated; zero new paid
calls, five formal services active, no deployment or production changes.
Next: new frozen held-out examples with the identical prompt/schema and
diagnostic capture, explicitly bounded separate authorization for live
calls. Distinguish observed rejection codes from causal inference;
prioritize explaining errors rather than tuning prompts without evidence.
Actual successful-case isolated application still pending. Existing
production 5b5983bd and v1 default unchanged.


## Four new live discovery diagnostic cases — 2026-12-03

Frozen synthetic held-out suite evals/vocabulary_discovery_diagnostic_holdout.py,
commit 7cbbc33f3415c19b4df53d82c67896352d888c5f,
blob a1170904004acf5ac8e99f29c0bca232fbfb6c1c.
Decoder blob 9064c1479fe75f0c6c1f39d90c2f8d1afd048938.
Same original prompt/schema, deepseek-flash, temperature 0.1, thinking
disabled, max 512 output tokens, one unknown pair per case. D01 delivery
dimension alias; D02 volunteer independent audience value; D03 undefined
partner category requiring uncertainty; D04 in_site value alias.
New developer-authored examples, not a paired or independent blind benchmark.
Fixed upstream proposals; no reference answers supplied to model.

Offline preflight/staging 2062931a-883e-4a9b-bb68-7dbac9039150 exit0,
four reference responses expressible, zero calls, prior mappings unchanged.
Workspace /home/ubuntu/synora-discovery-diagnostic.Dc1y8o.
execution-plan.json SHA256 bc576f41b7b82d66101a25915509b0d895acdde547d6d42c08f826b689e8c4dd,
review-reference.json 2ec40899a1976fa2246209f59e5bf07c2e8718bc25345705a19bb351785d79ef,
offline-preflight.json 6b780abaf1d1d214e8a6209eebb52e6c6727a33e608b7f876dd5dd37f7c87a34.
One-shot driver reused from prior verified run with only frozen suite,
paths, grant, call cap and diagnostic capture changes.
Driver SHA256 8735d1e64c999b79eec48d2367be2015d9f0b775d5e617e07901f9f21045da26,
host-once.py 680421eac2238b2232e89c1f270ecde77413cfa5c85f7f363a983a8b175611b7,
manifest 0271b9ec75e2e82fd9866ad1e4313a713daca796eab98053abc84f73595a1dfb.
Missing grant rejected, zero calls before live authorization.

Bounded isolated maintenance f3bbbd18-301c-4aa1-a3b9-dc6da7315ac9
succeeded/exit0, four returned, no retries, production metadata
save/compare passed cursor 59/private calls 27; original host restored,
temporary grant and runtime override removed, all five formal services active,
RESTORE_CHECK=0. Backup /home/ubuntu/synora-chat/data/discovery-diag-before.pwOH29.
Readback 8ece5c91-1ce5-47c2-9a60-40c77d5ae23f exit0; detached
real-four/diagnostic-review.json SHA256
1f1f3c69c329b2385d7e4bd2e7fe59a537056fd6a0f3e61545863bdc11899068.
D01 dimension_alias matches, 823+155=978;
D02 new_value expected, rejected item_identifier, 821+162=983;
D03 uncertain expected, rejected uncertain_mapping, 825+171=996;
D04 value_alias matches, 833+160=993.
Total 3302 input + 648 output = 3950 tokens (sum of four readback rows).
Valid 2/4, exact disposition and canonical mapping match 2/4 overall
and 2/2 valid; both valid evidence quotes satisfy membership and nonempty
rationale. Full semantic rationale not independently reviewed.
No observed false merge among valid cases, invalid is not a success or
correct abstention. item_identifier only means a checked identifier failed,
not which field or why. uncertain_mapping means an uncertain item supplied
nonempty canonical dimension/value or quote; specific field unknown.
No raw rejected response retained or recovered. These two diagnoses cannot
be retroactively assigned to earlier V01/V03/V06. Prior and current results
remain separate, no causal model-quality comparison from different cases.

Next: design a compact operation-specific native wire encoding, favor
fixed disposition variants/indices and omit inapplicable mapping fields
rather than requiring the model to repeat identifiers and empty strings.
Keep explicit input binding, strict evidence, all semantic/permission
checks, no correction of rejected v1 output, and preserve v1 byte-for-byte.
First prove offline lossless conversion to existing validated candidate
semantics, with explicit ambiguity/no-change cases. Compare new candidate
and v1 only on a separately frozen fresh paired test set if justified.
Actual successful-case isolated persistent review/application still pending;
do not claim live end-to-end acceptance. No new ledger layers, no ordinary
chat call increase, no retries of frozen cases, no production deployment,
migration or permission expansion. Production 5b5983bd and v1 default frozen.
Server documentation remains unsynchronized.


## Compact vocabulary discovery wire candidate — 2026-12-03

New synora/vocabulary_discovery_compact.py at
ec8363166faeeef118ac21bf2dced17c0db5bf25; opt-in adapter selection
567c46ddae16ad53ac9ee08956bd32c4f8e89eb8; tests
3efe21b8565e3ea3373dc2bc3dfbcc24cdfa3a56.
Compact-v1 derives pair handles and permitted alias-target handles from
the exact frozen input. The model chooses semantic disposition, a
pair-local offered target for aliases, verbatim evidence for non-uncertain
items and rationale. New dimension/value identifiers are reconstructed
from the supplied pair and existing canonical dimension, not generated.
Uncertain branch has only pair/kind/rationale; new branches add quote;
alias branch adds target. Closed strict anyOf variants, bounded request,
local exact handle/branch checks, then expand to the existing v1 internal
proposal and reuse original _extend validator, impact review and claim
application. No new semantic inference by the system, no guessed aliases,
no repair of rejected v1 outputs. Existing call slot retained; variant
envelope and payload fingerprint differ, so changing wire variant cannot
resend the same admission. Default v1 unchanged; frozen prior plan hashes
verified exactly.

Actual isolated job 2ebe638e-51e6-4499-9bca-5d5d0682a709 exit0,
workspace /home/ubuntu/synora-discovery-compact.FzHaJ9; source blobs
0b920d4f46459d48c0e69605ec6fcc2067e69d87 and
aae45268a1ed379528e315b2e4fb4d171b8e55ae; test blob
c7e3855c692d91c4f62820d496b2726da3cc360a.
Nine new tests passed in 0.226s. All ten synthetic reference envelopes
convert to identical normalized v1 results; old V01-V06 and D01-D04 plan
hashes unchanged. Closed branches and exact input scope, bad/cross-pair
handles, extra fields, wrong evidence, incomplete/duplicate pairs,
mixed output and malformed JSON rejected; partial uncertainty remains
uncertain. Same-slot opt-in adapter fixture runs approved vocabulary
impact and bound claim application, preserves original native response,
blocks cross-variant resend; uncertain cannot write; unknown variant
rejected. No actual provider calls or previous paid-request reruns.
Five formal services active, no formal deployment/data/permissions changes.

Limitations: provider acceptance of this exact dynamic strict schema and
semantic benefit untested. Input now includes additional deterministic
handle catalog and enum schema, so fewer output fields do not guarantee
lower total token use. Still limited to original discovery semantics,
does not handle simultaneous dimension/value alias creation for one pair,
and retains trusted semantic approval and impact boundaries.
Next: freeze a small fresh paired v1/compact-v1 suite with identical
underlying data, compare exact disposition, evidence compliance, invalid
diagnostics, actual input/output tokens and correct abstention; test
preflight/provider schema before bounded separately authorized calls.
Do not rerun prior real examples or treat synthetic reference equivalence
as general model accuracy. Existing successful real cases' isolated
persistent application remains pending. Production 5b5983bd/v1 default
frozen, no deployment, migration, permission expansion or per-chat calls.
Server documentation remains unsynchronized.


## Fresh paired discovery wire evaluation — 2026-12-03

Frozen suite evals/vocabulary_discovery_wire_pairs.py at
c8fea970c88a439a2a9751a0c58584299fc6cb31, blob
411616a0fe0cffa30c9fd7a423ed6975fe979e34. Five new developer-authored
synthetic single-pair cases; same underlying observations, fixed upstream
claims, vocabulary; alternating arm order; one call per arm per case.
Both deepseek-flash, temperature 0.1, thinking disabled, max 512 output.
Only wire protocol/prompt and derived handle catalog differ. No references
in transmitted request. Offline preflight and staging
4b24b3e7-f02e-4f72-a7f1-51d1753c9786 exit0, ten reference responses
expressible with equal normalized results. No paid calls in preflight.
Workspace /home/ubuntu/synora-discovery-pairs.kY4r0o.
execution-plan.json SHA256 f4ddaf77f1c557589f904d87a1a73b9b4a99708a253c9ebbb5aae9fcd3baf3c8,
review-reference.json 9bd96b826e0f0368c16e91cb83c75562bc09ecc9b6a7c5cee80d0358bdeb8096,
offline-preflight.json 4c5ebdaa224f1eb50de0fd46a4d3735bd7c07dbb100c66c23a967451b0aeccc2.
Driver SHA256 649c3f041ad5e1bae9092a12aa6e92d8ecf86d8cb403df335606c48e54dc1bc8,
host-once.py 189c0400c6623f19d85526466ce7515d37e8786224d7296cb266eaade6412d92,
manifest bb57a63749106f65f5b3c09b366be9c6bcb2de19d5429da97b0d8688d92c0fd9;
missing grant denied, zero calls. Live bounded maintenance
f7723807-ee83-45bb-a7ed-e94cb8790c93 exit0, 10/10 provider responses,
no retries, production metadata compare passed cursor59/private calls27,
original host restored, temporary grant/override removed, five services
active, RESTORE_CHECK=0, backup
/home/ubuntu/synora-chat/data/discovery-pairs-before.t1zIP1.
Review readback 99ba3b59-48ce-458d-9725-7ab0b2f02e8d exit0,
real-pairs/paired-review.json SHA256
f9c4731311e96c082f0c2f12fc5ec312db8fee2be44729e059cce2badbe26c26.

| Case | Expected | v1 | compact-v1 | v1 input/output | compact input/output |
|---|---|---|---|---:|---:|
| P01 | dimension_alias | match | match | 826/158 | 939/125 |
| P02 | new_value | invalid:item_identifier | match | 817/158 | 961/118 |
| P03 | uncertain | invalid:uncertain_mapping | match | 826/166 | 970/107 |
| P04 | value_alias | match | match | 829/161 | 969/135 |
| P05 | new_dimension | match | match | 822/161 | 805/127 |

v1 valid/exact disposition+canonical match 3/5; compact 5/5.
All valid outcomes satisfy quote membership/uncertain empty-quote and
nonempty rationale; full rationale semantics not independently scored.
Two paired wins, three ties, no losses. Compact dynamic strict schema
accepted on these five single-pair requests. v1 4120 input +804 output
=4924, compact 4644+612=5256, total 10180 actual tokens, 10 calls.
Compact input +12.72%, output -23.88%, total +6.74%.
Observed tokens per matching result 1641.33 vs 1051.2, not a monetary
cost estimate, and not generalizable. Small developer-authored set, one
sample per arm, no inference of broad accuracy or statistical significance.
No actual vocabulary/claim application or production deployment.
Next: prioritize isolated persistent review/application of the four
successful non-uncertain compact results and one correct abstention,
reusing exact retained result receipts without more paid calls, verifying
source/result binding and restart retrieval. Keep real response evidence
separate from synthetic upstream claim lineage; do not relabel replay as
a new live end-to-end call. Study unresolved multi-pair cases, exact
source binding at impact commit, and independent semantic review before
any production switch. No rerun of frozen cases. Production 5b5983bd
and v1 default frozen; no deployment, migration, expansion of permissions
or new per-chat calls. Server-side documentation remains unsynchronized.


## Detached persistent replay of real compact discovery results — 2026-12-03

New evals/vocabulary_discovery_replay.py at
c01723e6ccd281ae421d51dc55450d12b40d8d21, blob
df4d82e75b4bbe0707670e7b1bcb7e036426d350.
Reuse frozen P01–P05 compact-v1 result receipts from
/home/ubuntu/synora-discovery-pairs.kY4r0o. Verify exact plan and reference
hashes, paired-review hash, started/request/result linkage and each original
receipt hash. Revalidate stored normalized items through existing _extend
and match reference dispositions and canonical mappings. No new inference,
raw response reconstruction or fabricated model_calls/usage rows.

Five separate experimental identities and databases with explicit synthetic
source tag, genesis, trusted reference fixture approval. P01/P02/P04/P05
use existing VocabularyImpactReview and ClaimApplication transactions;
bind original real discovery receipt/request hashes, frozen plan/review
and synthetic upstream data hash to vocabulary approval evidence.
Recheck external receipt immediately before impact commit and again inside
claim transaction; verify impact audit, vocabulary head, original claim
preview and structural blocks; write separate replay audit event atomically
with claim state and receipt. Local replay observation time differs from
frozen original time and is explicitly recorded; no claim of original
live admission or live native ledger. P03 uncertain leaves genesis vocabulary
and empty claim state unchanged (no claim admission).

Actual job 4b7d065c-bac8-4899-aa83-52d7713ef5ee succeeded/exit0,
workspace /home/ubuntu/synora-discovery-replay.0p7fLj, five isolated
databases under detached-replay. Four applied, one abstention preserved.
Separate Python invocation reopened all five; four verified raw/canonical
retrieval, old vocabulary not retrieving new claim, missing-context
nonretrieval, exact duplicate receipt and incorrect digest rejection.
Reopened state hash, vocabulary head, audit binding, SQLite quick_check
and absence of fabricated model call/usage records verified. Explicit
denied approval checks for both stages. Five formal services active.
Zero new model calls, no production writes/deployment/permissions changes.

Limitations: replay uses trusted fixture reference comparison rather than
independent semantic reviewer; synthetic upstream claim, not live
end-to-end or OS/service restart. Claim and vocabulary commits are
separate existing transactions; not a cross-stage atomic rollback proof.
External discovery receipt is checked immediately before impact commit,
not revalidated inside that existing impact write transaction. Replay
audit is separate from the normal native-call binding; no production
source-bound impact commit implementation. No new injected rollback
test in this run; previous isolated rollback tests remain the evidence.
Next prioritize a small native source-bound impact commit path reusing
shared transaction helpers, rather than creating another ledger. Bind
exact discovery result and source to approved impact and verify within
write transaction, cover revoked/stale/tampered source and preserve
historical receipts. Then address multi-pair and independent semantic
review, only if justified. No new paid calls required for those offline
checks. Production 5b5983bd and v1 default remain frozen; no deployment,
migration or permission expansion. Server documentation unsynchronized.


## Transaction-bound discovery source verification — 2026-12-03

Shared impact transaction refactor eb52900fb72aeca12da5b7b91304b613dff43dc5,
source-bound discovery commit 81372fa9a2b4d88d7ca77a0696961a8f62f06b24,
tests 6da55bd4f72a5fda233f4fe7310fbdd8a2d0438c.
VocabularyDiscovery.commit_impact is an opt-in trusted entrypoint.
Within the existing private Store write transaction, verify the separately
approved impact digest and matching source event, rebuild the original
native admission, discovery request fingerprint and completed candidate,
and compare the exact discovery result hash against the approved evidence.
Recompute all-target impact and vocabulary head, reuse shared
VocabularyImpactReview._commit_prepared for atomic revision/head/audit
writes and repeated authorization checks. The impact event records a
verified_discovery marker (contract, source/admission events, result
digest, slot and wire contract). Legacy preview shape and ordinary
impact receipt format preserved. No schema/ledger additions, new
model calls, model-supplied authority or automatic semantic approval.
Repeated stale impact approval rejected without another write; old
historical review/event/snapshot retained after later extension.

Actual isolated job 7cea918e-855d-434d-a895-6f83740f45ab succeeded/exit0,
workspace /home/ubuntu/synora-discovery-source.LJ6nf9.
Source blobs 11f2c8178951692e4936271582356ca482e8f335,
ef458ada9a60e19c36e4c903d7e4d91703ba46a3; tests
56d6a4a05c105ab775ae1b01c62e9c7494e839a7.
10 new source-bound tests pass (1.038s): audit failure rollback,
otherwise-valid changed discovery result, fingerprint mismatch, changed
native result, revoked admission, stale vocabulary, new target, wrong
source/digest/authorization including prewrite revocation, history and
subsequent claim application, compact-v1 compatibility and cross-wire
rejection. Nine existing impact tests rerun because the transaction
helper changed, all pass (0.624s). Five formal services active, zero
external API calls, no deployment, production data or permission changes.

Limitations: fixture model responses, not live autonomous semantic
review. Legacy direct trusted impact commit remains available, so source
verification is not yet a mandatory production gate; database-local
consistency is not protection against full privileged DB compromise.
Vocabulary and later claim application remain separate transactions.
Next prioritize multi-pair semantic boundary assessment: ambiguous
candidate targets, partially uncertain sets, mutually incompatible
alias proposals and conflicting normalized conditions. Reuse current
contracts, do not add bookkeeping layers. First offline characterization,
then decide whether independent semantic review and fresh bounded live
evaluation are justified. Do not resend frozen real cases. Production
5b5983bd/v1 default frozen, no deployment, migration or permission
expansion. Server-side documentation remains unsynchronized.


## Multi-pair vocabulary semantic boundaries — 2026-12-03

Added characterization-only tests/test_vocabulary_multi_pair_boundaries.py,
commit 514d9154940c9038062a6b863109500ac2a38b77, blob
6b7ce7b5e40f9bbb7cbada0b157162c75fc4a54f. No core module, wire
contract, authorization or production changes.

Actual isolated job ee1b0b4d-a34b-42fd-bf2e-0d7794e7dd1e
succeeded/exit0, workspace /home/ubuntu/synora-discovery-multipair.BIzcfh.
Ten new characterization tests passed (0.249s), zero external model
calls, five formal services active. Both wire variants accept consistent
multi-value dimension aliases, including reversed item order, and
multiple values of one new dimension. Reject incompatible alias
destinations and a new dimension colliding with a dimension alias,
including reversed item order. A mixed uncertain/certain proposal can
incidentally map an uncertain pair via a global dimension alias;
the whole result stays uncertain, and the impact entrypoint refuses
partial application. Do not silently apply just the apparently certain
subset. A combined new dimension alias plus new canonical value for
one pair is not expressible under the current contract; safe abstention
is available. Ambiguous offered alias destinations can yield two
different structurally valid candidates with the very same quote
(e.g. reader:audit -> audience:audit versus purpose:audit).
The latter is semantically wrong in the explicit synthetic observation,
despite passing structural and quote membership checks.

Integrated fixture tests show a valid vocabulary extension may commit
even though normalization of the originating claim's entire condition
combination later produces a contradiction. The bound claim application
blocks that claim, but the already approved vocabulary revision remains;
the stages are separate transactions. When each individual pair is
already mapped and only the combination is contradictory, discovery
does not call the model; claim application is blocked. These are
observed boundaries, not proof of model semantic accuracy. No change
to the current diagnostic label unmapped_claim_scope, which covers
both unknown and contradictory scopes.

Next: prioritize detached, bounded independent semantic review of
actual candidate mappings and entire originating claim scope against
exact observation/evidence, rather than further bookkeeping or relaxing
validation. Design explicit reject/uncertain/agree dispositions and
evidence-linked rationale; never equate reviewer agreement with authority.
Reuse existing trusted approval and transaction boundaries; first
offline synthetic adversarial assessment, especially plausible wrong
aliases, incomplete evidence, mutually dependent pairs and contradiction
after normalization. Assess whether an independent model reviewer is
useful enough to justify a separately bounded paid experiment; no
per-chat calls or automatic production approvals. Existing combined
alias/new-value expressibility and separate transaction behavior remain
explicit limitations. No reruns of frozen paid cases, deployment,
migration or expanded permissions; production 5b5983bd and v1 default
remain frozen. Server-side documentation remains unsynchronized.


## Detached independent semantic second-opinion contract — 2026-12-03

Added synora/vocabulary_semantic_review.py at
56ebc65acf477d7a0730e2bda98b30ba7b5cfa03; tests
1bc97c340e9d6c1331b7b671e3747c4c7380fd48.
Pure detached prepare/decode, no transport, ledger, commit integration,
provider selection or authority. Revalidate exact normalized discovery
candidate using existing _extend. Reviewer sees original observation,
relevant known vocabulary, each candidate mapping (including proposed
quote, excluding proposer rationale to reduce anchoring), and full
conditions/text of all affected added claims in discovery input.
Complete unknown-pair coverage required; max eight affected claims,
32KiB request, 512 output tokens, temperature 0.1, thinking off.
Exact target IDs, closed strict agree/reject/uncertain variants,
one judgement per target, verbatim nonempty observation quote and bounded
rationale for agree/reject; uncertain rationale without quote.
Bind complete candidate digest including hidden rationale, exact input
and rebuilt request digest. Invalid response retains no raw output,
returns uncertain and no judgements. Aggregate rejects if structural
unresolved/contradictory scope or any reject; otherwise uncertainty in
candidate or reviewer prevents agreement. All outputs advisory,
applied false, authority none. Does not certify semantic correctness.

Actual isolated job 7486fc33-8ff0-4f13-aede-ed00a0e1ef57 succeeded/exit0,
workspace /home/ubuntu/synora-semantic-review.rO0SBT.
Source blob 2289fa9b4ad8bf05d539ed087389b73a3598d76e, tests
95fc1c970bb492ccd16eba2fe628bbf9fa1697be. Ten new synthetic adversarial
tests passed (0.027s): complete input and hidden proposer rationale;
five frozen reference shapes (no paid replays); plausible wrong alias
can receive rejection, but simulated erroneous agreement still carries
no authority; normalized contradiction overrides unanimous agreement;
incidental mapping cannot promote candidate uncertainty; reviewer
uncertainty; malformed/duplicate/missing target, false quote and authority
field rejection; raw nonretention; exact request and full candidate pins;
missing affected claims and tampered candidate spec rejection.
Five formal services active. Zero new external API calls. No production
data, deployment, migration or permission changes.

Limitations: fixture reviewer responses do not demonstrate independent
model judgement or provider acceptance. The request includes candidate
mapping/quote and normalized scope, so it is not blind; only proposer
rationale withheld. Unresolved scope currently conservatively classified
as aggregate reject even if original candidate is explicitly uncertain;
review judgements retain uncertainty. Scope includes affected added claims,
not every native edit or historical claim; existing broader impact review
remains separate. No live reviewer or trusted commit integration yet.
Next freeze a small new adversarial semantic-review holdout with correct,
plausibly wrong, insufficient-evidence and contradictory-combination
candidates; assess per-target and aggregate reviewer judgments, false
agreement/false rejection/abstention and token costs. Include ambiguity
and multi-pair cases. First offline reference/preflight; only then consider
separately bounded authorized live second-opinion inference using an
existing supported model/provider, not new gateways or a call every chat.
Do not rerun frozen paid cases. Production 5b5983bd/v1 default frozen;
server documentation remains unsynchronized.


## First real Qwen semantic second-opinion evaluation — 2026-12-03

Existing Qwen gateway supports JSON objects, not arbitrary native strict
review tools. Keep gateway unchanged. Explicit detached JSON review variant
with the same local judgment validation, native path preserved:
d95b757879d25c50f58ca0e35e702cf03413f49d (source blob
4f5c04649b0dff671ede1195da713dc178080383).
Six fresh developer-authored adversarial cases in
evals/vocabulary_semantic_review_holdout.py at
5d68f7311f7058453eeaa98d0123bf63b646d23e (blob
163cb964d46f21247b35a2b34f7f7f7618457ea0). Synthetic upstream candidates,
not actual DeepSeek proposals, and no reference judgments or proposer
rationales sent to Qwen. Thirteen targets total. R01 correct alias,
R02 plausible wrong alias, R03 insufficient evidence, R04 contradictory
whole scope, R05 mixed wrong/correct mappings, R06 correct new value.
Offline job 53c78236-eb0f-4fa1-a57b-c6bcb8464bb4 succeeded/exit0:
10/10 affected prior review regression tests and 6/6 new reference
preflights, JSON/native judgments and outcomes equal, zero model calls.
Workspace /home/ubuntu/synora-semantic-qwen.SVSYxG.
Plan d7d51a261df102cb8b570c4b70947724edf1e361b47455fea63baaf0be7343aa,
references 0dbc1763d47e28cddf1fb45bc2d80810992c0a485fb936ded8ff9292c9720eee,
preflight aef4cb04e5af3e59c3309653a7a76a794dd159aad2af38eddf9b5fae9ff6953c.

Read-only service metadata 8d79f006-a337-4b64-8595-64cc5fec3fe8 identified
existing client /opt/mio-yuexi/reme. Default Python capability check
0cb05ba5-2804-4488-a340-bfdc23098719 failed before inference because httpx
was unavailable. Consulted operations experience database; service
interpreter/workdir metadata d4a8bd61-4e18-4f41-abde-0093c7a8eddf
identified /home/ubuntu/reme-pilot.UMyR14/venv/bin/python and existing
release working directory. Using the actual service interpreter,
437937ba-cb87-4ec4-ba1d-b876044eeebc succeeded with existing configured
qwen3.7-flash client check, no model call, no dependency installation,
configuration output or credential extraction. Reuse normal role client
with existing role checks, no new gateway/listener.

Fixed one-shot driver evals/qwen_semantic_review_once.py at
e7eeff5fa0857eba575fae530ead1da16fff87bf (blob
f7e50f34d7db802ca636096cd50b7d68666b8aed; SHA256
e632f98e8a04fdb04b8a84956f3596f765de5157174f26abc92adaabe1ebc735).
Staging b39d056e-54bd-4da5-8842-ced1a8779757 exit0,
manifest 7d999e062a9868eae185e204925bfc0f36e45fd500d6f89c1a81a6525e67b614,
missing grant rejected, zero calls. Root-authorized bounded isolated
job 6ff9203a-a65c-465f-a6ad-dab21d714b09 succeeded/exit0: six
qwen3.7-flash JSON role-client calls returned, no driver retries,
max requested output 512, requested temperature 0.1/thinking false,
temporary experiment grant removed, cleanup check 0, five formal
services active. No formal service interruption or gateway change.
Only synthetic inputs and isolated receipts; no cognition application.

Scoring job 33cc09a5-3d7e-450a-9325-9a38ba16e5fe exit0,
real-review/scored-review.json SHA256
0233c2e64cbedcc4ba61c1de82f25bc44abe2e3a8fe9fe511aa334d9bc1f60a1.
Detailed output security-filtered; fixed aggregate-only readback
bc864d5c-25af-4951-b0e6-044b8806e035 exit0; no raw text recovery.

| Case | Expected aggregate | Model aggregate | Effective aggregate | Structural blocks |
|---|---|---|---|---:|
| R01 | agree | agree | agree | 0 |
| R02 | reject | reject | reject | 0 |
| R03 | uncertain | reject | reject | 0 |
| R04 | reject | invalid | uncertain | 1 |
| R05 | reject | reject | reject | 0 |
| R06 | agree | agree | agree | 0 |

Valid cases 5/6; exact aggregate 4/6 (model and effective);
target matches 7/13 (invalid targets counted incorrect).
Target confusion matrix, columns actual agree/reject/uncertain/invalid:
expected agree 5/0/0/1; expected reject 2/2/0/1;
expected uncertain 0/2/0/0. Two false agreements among five reject
targets, two explicit uncertain targets incorrectly rejected. No
case-level false agree on the three reference reject cases, but this
does not demonstrate safe independent judgment. R04 invalid response
retains deterministic structural block and effective uncertain, not
a successful rejection or model agreement. Full rationale semantics
not independently scored. Actual usage 2817 input +1299 output =
4116 tokens across six calls. Small synthetic set and one sample
per case, not a paired provider comparison or general accuracy estimate.

Next: offline separate independent model judgments from deterministic
blocking; distinguish evidence insufficiency from explicit contradiction
in review instructions and scoring, and inspect whether model-specific
JSON output constraints account for the invalid case without recovering
discarded raw response. Consider a fresh bounded paired reviewer
experiment only if justified; do not rerun R01–R06 or assume consensus
is reliable. No automatic approval or production reviewer integration.
Production 5b5983bd/v1 default frozen, no deployment, migration or
permission expansion. Server-side project documentation unsynchronized.


## Architecture checkpoint: scoped cognition in reply input — 2026-12-03

Freeze further vocabulary/second-opinion optimization for now. Return to
overall cognition use and evolution rather than growing validation
mechanisms. Candidate module inventory job
e290364b-a2dc-4590-91d2-34b4906189f1 exit0 at
f04b6c79c307a7371d8df8b346a16a89541fc276; confirmed existing structured
claim storage, reviewed updates and condition selection are detached
from the deployed whole-state chat context.

Added synora/claim_context.py at cdf0faeea5874078ad9bd2a0605fe0e73fc1c163,
blob 7618d90da05f68323466ccf122a2060448039181.
ScopedClaimContext reads existing claim state and vocabulary in a single
private DB snapshot, with explicit trusted topic/time/context and
authorization. Exports applicable claim text, conditions, attribution and
effective interval, claim/vocabulary revision and head, unresolved keys,
conflict/omission flags. Does not export raw evidence, unrelated records,
historical alternatives, native proposal or evidence IDs in claim rows.
Bounded 8192 bytes, fail closed rather than silent truncation; no new
table, gateway, inference, permission or chat registration.

Scenario tests tests/test_claim_context.py at
45035f08900d1da7625c41014bb37563f4804990, blob
ec4da21d95b6485aa22ae498e22ccd143cf94b9e.
Actual isolated task 3ffb72e8-d88b-4891-9006-e9254f2eda2a succeeded/exit0,
workspace /home/ubuntu/synora-claim-context.zOABoo.
5/5 new tests passed (0.895s). Existing NativeApplication and
VocabularyNativeReview persist fixture correction of CSV default to XLSX,
with audit exception CSV and one-turn PDF request excluded from memory.
An explicitly authorized test-only context_reader reuses ChatChoices,
PrivateChat, Runtime and ChatRouter to place only the relevant projection
in actual mock-provider requests and publish replies. Ordinary/audit
scope selected correctly, historic query after reopening returns old CSV,
missing scope withholds both candidate format claims, no consent means no
claim injection, vocabulary change during inference discards stale reply
and repeated routing does not call again. Read-only state, foreign store,
denied authorization and budget checked. Five formal services active,
zero paid model calls, no production deployment/data/permissions change.
The earlier Qwen experiment remains evidence against automatic semantic
approval; do not treat reviewer agreement as correctness.

Limitations: trusted fixture supplies explicit topic, conditions and
message time, not automatic natural language context selection. Mock
reply transport demonstrates actual input and route behavior, not real
model answer quality. The experimental adapter is not registered in
production, does not verify semantic truth, does not remove earlier
messages from chat history, and reuses existing authorization race
boundaries. No migration of production whole-state cognition. Existing
detached structural and review protocols retained unchanged.

Next: evaluate how normal chat identifies which cognitive topics and
conditions are needed, without hardcoding a dictionary of user phrases
or adding a model call to every chat. Compare explicit scope selection
with model-assisted bounded context request in isolated scenarios;
test ambiguity, irrelevant memory, correction, and current-turn
overrides. Use the existing model decision capability and permission
boundary where appropriate. Prioritize retrieval utility and evolving
cognition over more vocabulary bookkeeping. No repeat of old paid
experiments. Production 5b5983bd/v1 default frozen; no deployment,
migration or permission expansion. Server-side documentation remains
unsynchronized.


## On-demand model-proposed cognitive context — 2026-12-03

New detached synora/claim_context_request.py e7d34c7bb0111b21822e027dd10c625e723b05c2,
snapshot request pin dd20d7ed104dffd2a2dbe5d218e1be012e8f4145,
source blob e958e1f895d686510c6a692aa286edf750ca8894.
Candidate ContextRequest uses existing ScopedClaimContext and private
state/vocabulary snapshot. Trusted caller supplies human message/time and
authorization. First model sees bounded catalog of active topics, logical
keys and canonical dimensions/values, no claim bodies. Exact JSON decision
either final reply + remember proposal, or one lookup of 1–4 distinct
offered topics with explicit conditions. Unknown conditions should be
omitted rather than guessed; invented identifiers, duplicate topics,
extra authority/time fields and malformed JSON rejected. Request includes
snapshot digest to bind existing model-call fingerprint; resolve
rebuilds snapshot and checks expected digest, then uses existing
ScopedClaimContext projection. A second inference is necessary only
for a requested lookup; final reply envelope cannot request another
lookup. Finish recomputes the exact first decision/projection and rechecks
authorization. Current-turn explicit request takes precedence in prompt,
retention remains advisory; no writes, new tables, transport, gateway,
production registration or automatic permission. Catalog up to 8192 bytes,
existing projection budget retained.

Tests initially 5bbf1eeb7e706aa6cc7baad8e1659b6e6178fc4c,
job c1fd84e3-3899-4c19-879f-ff079a559a90 failed exit1 during shared
fixture initialization (missing test-only reader binding, ten setup
errors, no tested behavior reached). Consulted operation experience
database, corrected fixture binding only at
77dd04170e3789e83bdae79397e49469e8abad9d, test blob
f8ef761ba74d2ae41a863580770dc3681a552bbc.
Actual isolated retest a6580b86-ba43-4166-84f2-f1b6e6c37117
succeeded/exit0, workspace /home/ubuntu/synora-context-request.l9seUK.
10/10 new tests passed (1.755s). Test-only orchestration uses persisted
synthetic triggering events, existing Runtime and CallLedger, fixed first
and answer slots, synthetic model replies. Direct reply one mock call,
requested lookup two, explicit-versus-proposed projection identical for
ordinary/audit, updated and historical cognition retained, missing scope
withholds format, current-turn PDF not persisted, malformed/foreign
lookup rejected, denied authorization no call, stale snapshot/revocation
rejected, second lookup invalid without third call, uncertain transport
never resent, repeat events reuse receipts, reopening retains request
and scope. Five formal services active; zero paid calls, no production
data/service/permission changes.

Limits: model decisions and answers simulated, not actual autonomous
topic choice quality or provider JSON compatibility. Fixture supplies
explicit trusted message and time, not real chat history or source
admission binding. Only active topic-level catalog; same-topic irrelevant
keys may be included, catalog metadata has input cost, no natural-language
semantic relevance guarantee. One additional inference only on lookup in
test runner; normal production route is unchanged. Current-turn override
is prompted and fixture-tested, not a deterministic semantic classifier.
Authorization callback and snapshot checks are local to detached adapter;
publication and durable provider/event orchestration not integrated.
Do not infer automatic retention or perfect scope accuracy.
Next prioritize a small fresh realistic synthetic conversation evaluation
for autonomous retrieval choice (unrelated chat, explicit scope,
ambiguous scope, correction, temporary override, unrelated topics and
same-topic relevance). Compare direct reply vs lookup, applicable
context and real answer quality, only bounded live model trial after
offline preflight and authorized supported transport. Prefer reuse of
existing model-call slots and current conversation boundary; avoid
another vocabulary/approval subsystem. Production 5b5983bd/v1 default
frozen, no deployment, migration, permission expansion or old paid
case replay. Server-side documentation remains unsynchronized.


## Realistic on-demand retrieval trial: transport boundary — 2026-12-03

Added evals/context_request_trial.py fd59ab9dd5a7af1cf03f399df9edc3e0789d2b2a,
original blob b3a79be0e5228e0afe5a02b640e1208fb41454b7, SHA256
68897228e025ed02a689a575696c57c4b301e062dd2d98c3a4ade2d67c378f30.
Six new developer-authored synthetic messages: unrelated chat, explicit
printed scope, ambiguous scope, durable correction proposal, temporary
override, unrelated topic retrieval. Separate reviewed synthetic private
claim/vocabulary DB with corrected default, printed exception, historical
value, same-topic irrelevant key and separate learning topic. First
request frozen before inference; answer request derived only from valid
lookup using existing ContextRequest; no real user content. Existing
Runtime/CallLedger, first and answer slots, max 12 calls and requested
512 output tokens per call, qwen3.7-flash JSON mode. Reference markers
separate, not transmitted; lexical markers alone do not establish
semantic quality. Correction is only a retention proposal, not a write.

Preflight b405e1fd-6917-4c80-bb93-7869102d40b8 exit0,
workspace /home/ubuntu/synora-context-trial.WxP8b6.
Plan a5064974c5d0a2586d6cf77433ab7bd54389d2a22e72fadaa79176a5cbc47a6d,
reference c7a25baa36d0e130cc3dd7c41cb2eab90c0000b0879ac7f4fcb6132165b95cea.
Six frozen cases, reference projections verified for explicit/ambiguous
and distinct-topic lookups, missing scope withheld, historical value
excluded, no claim body markers in first request. Existing role-client
capability check passed, missing independent grant rejected, zero calls.

Actual bounded authorized task 3e9d2f2c-edd7-49f5-a96f-8961823a4f4f
exit0 as a safely stopped batch, NOT successful inference. First client
invocation C01 uncertain; RuntimeWarning coroutine native_request was
never awaited, consistent with synchronous role client owning an
asyncio event loop while invoked inside Runtime's loop. Remaining five
unattempted, zero provider results, no answer calls. Isolated cognition
state unchanged, temporary grant removed, CLEANUP_CHECK=0, five formal
services active. Original score digest
173369fb513161121fdd82a0fdd5a400a1d6fe91f2d918501a5b3cab623d4815
incorrectly flagged usage complete with zero observed counts for an
uncertain invocation. Do not infer zero cost, upstream receipt absent.
No automatic retry or overwrite of original evidence.

Driver-only fix 6c5ef697a9953a9045d0c33a7db1a5fd83642015, blob
f4c7fa3f6c0f8452371abadef6c35588eb16f3b5: asyncio.to_thread for existing
synchronous role client, uncertain usage marked incomplete.
Regression tests 810999dd5eb25434fd434bb5a05798d99a488fcc, blob
a33210f8791ac3d8f84b9fa68d5a80f113da245d.
Actual task bb5266d1-a032-4e8f-b5c4-c0823462ca68 exit0,
workspace /home/ubuntu/synora-context-trial-fix.HobyXG, 3/3 synthetic
tests in 0.017s: client-owned loop runs once, no-grant refusal and
transport exception without retry, uncertain usage incomplete.
Read-only original receipt verification: one uncertain first call,
no second slot, five unattempted, SQLite quick_check OK, grant absent.
No new provider calls. Existing cognition/request core unchanged.
No production data/config/service/permission change. Consulted operation
experience database; correction recorded here as project-specific
evidence.

Next: use repaired driver for separately frozen, authorized fresh
retrieval experiment, only after checking transport boundary and
accounting. Do not resend C01 or restart original stopped batch.
Unattempted cases may be used in a separately bounded new plan, with
clear provenance; never treat first batch as completed or report known
token cost. Assess autonomous scope choice, response markers, retention
proposal and same-topic irrelevant projection, then decide whether
further integration is justified. No new gateway or vocabulary/reviewer
subsystems. Production 5b5983bd/v1 frozen; no deployment, migration or
permission expansion; server-side project documentation unsynchronized.


## Remaining five real on-demand retrieval cases — 2026-12-03

Continuation driver daafad71fb95a72260c99ae1d65c74e6feb1cd77,
blob 16e45be9486ba407cf21db0ffda9c7b0cdfc461a, SHA256
69ec4fc9d73ed6fec2929667f221f0288c268b23a9f9619376dfb09e06cd0fda.
Read-only original boundary validates exact original plan/reference/batch,
only C01 started/uncertain, no answer slot and no old grant. Excludes
C01, uses only original unattempted C02–C06 in fresh isolated state/plan;
max 10 calls, 512 requested output each. Existing role client, thread
boundary and permission recheck within thread; no cognitive core changes.
Preflight job 32c9f73e-355b-4d83-b8fc-a63d72591edf exit0,
workspace /home/ubuntu/synora-context-trial.zAbXJ0.
Three affected driver regression tests pass (0.021s), five frozen
cases, missing grant rejected, zero model calls.
Plan 0cbb11035025f5c2061edaa9ce46ec67c24fdfad93d934eb2338bdadfc759ae0,
reference 018f8882d1661409ab16bc2e541cb723a763864fd6afebc660a8ad4b248cc040.

Live job 822bb563-b9f6-4739-971d-64164cd3a490 exit0, five cases returned,
six actual qwen3.7-flash JSON calls, no retries, state unchanged,
temporary grant removed, cleanup 0, five services active. Score
0cab99de225576868cdf53ebd1185458ed58d6b523b8fc8e6a31d854c8b8aac2.
C02/C03/C04/C06 invalid lookup; C05 valid lookup (unexpected) and
valid final reply, but expected decision, answer markers and remember
all fail. Exact strategy 0/5, valid first decision 1/5, valid final
answer 1/5, lexical answer and retention-proposal reference match 0/5.
All five first raw decisions have the lookup envelope shape.
C05 injected unrelated same-topic archive key and final reply contained
current temporary code, old printed code and archive code, remember true.
This is not a proof it ignored the temporary code entirely; it did not
meet frozen reference. No retention or other claim write. Observed
2271 input +166 output =2437 tokens, complete for this new batch only.
Original C01 cost still unknown; do not sum as a complete six-case trial.

Readback 831d0ba0-39d2-48c9-bdac-3c0ac4d9b02b exit0 confirmed exact
request fingerprints, six completed ledger/usage rows, SQLite quick_check,
original boundary and removed grant. Initial read-only diagnostic
bec42649-0bbd-40de-aa2b-f08855e1aacf exit1 because relative path was used
for file URI, corrected by resolving absolute path, no model rerun.
No raw reply text output. Fixed-category counts job
f1199269-a55b-4281-b76b-233aeb586899 exit0: C02 one unknown condition
value; C03 two queries with duplicate topic and two logical keys
misused as dimensions; C04 one unknown condition value; C05 valid
one-topic one-condition lookup; C06 one logical key misused as dimension.
All topic names known. This distinguishes scope-contract rejection
from JSON-envelope shape and transport failure. It does not establish
the model's underlying reasons or general capability.

Decision: do not integrate current model-directed lookup contract into
production. The model appears over-inclined to lookup on this tiny
synthetic sample. Next prioritize simpler cognitive-use design: separate
logical key selection from condition names, explicitly allow direct
reply when the message itself provides the answer, distinguish unknown
scope from invented values, and reduce model-visible catalog complexity.
Consider deterministic scope handles or key-level retrieval with
explicit unresolved scope; no fuzzy silent repair, no relaxed permission
checks, no automatic extra review calls. Test offline first and use
fresh bounded examples only if a meaningful alternative is ready.
Do not resend C01–C06; no production deployment, migration, gateway
changes, permission expansion or new subsystem. Five synthetic cases,
one model sample each, lexical markers only; no natural conversation
or DeepSeek comparison, no accuracy generalization. Formal
5b5983bd/v1 remains frozen. Server-side documentation unsynchronized.


## Compact key/scope handle retrieval — 2026-12-03

Following the five-case Qwen failure, introduce a genuinely distinct
detached wire rather than accepting or silently repairing invalid v1.
Optional exact key filter before existing scope selection:
cf5f3cda927d5323cdde353148ea81986a452490, blob
48f8293963e8aced6fe0fa5b26891780aa91c160. Default unchanged.
HandleContextRequest in synora/claim_context_handles.py
68afb1728277c942261edc6933232cb6932361f3, blob
1f888311d84c966cad22ed4a932becd5d4123b0c. Catalog active logical keys
and key-specific canonical scope choices, deterministic k/s handles,
no claim bodies. Only dimensions used in normalized active records
offered, with existing canonical values; at most 32 keys, 256 scope
handles, 8192-byte catalog. Exact disjoint reply+remember or lookup
with 1–4 distinct offered key IDs and per-key scope choice IDs.
Missing scope remains unresolved, duplicate dimensions and cross-key
handles refused, no model-selected time/target/authority, no fuzzy
repair. Filter complete selected key group BEFORE existing scope
selection, retain all histories/overrides within it. Combined projection
8192-byte cap, exact snapshot pin and finish recheck retained. Prompt
direct reply first for self-contained requests/corrections/temporary
instructions; semantic choice remains model judgment. No new table,
transport, provider, production registration or automatic retention.

Initial test job d871946f-2a85-478c-971f-3b9e06ef2901 failed exit1:
three tests passed, five errors due to test-only choice helper shadowed
by reused ChatChoices instance. Consulted operation experience database,
renamed helper only (no assertion/core changes), final test source
09090563d1b29ed8d2b25f36242340d41727bd67, blob
bffefde0abebd3d4775415b519d84aea5664fbca.
Isolated job d3c29888-781f-4ad1-8d7c-3c3aaf15dc00 succeeded exit0,
workspace /home/ubuntu/synora-context-handles.7Sh8fs. Eight new tests
1.243s; five original scoped context regressions 0.733s; ten original
on-demand regressions 1.606s; 23/23 total. Verify correct specific/default
selection, unrelated same-topic key omitted, missing scope blocked only
for requested key, multiple keys in same topic, invalid/duplicate/
contradictory handles, old wire unchanged, budget, authorization,
snapshot/reopen, correction/temporary reply advisory only, final lookup
refusal. Five services active, zero external API, no formal data,
configuration or permission changes. No real model semantic performance
claim; compact handles do not guarantee correct relevance/scope choice.
The catalog budget can fail closed on large state; metadata still has
input cost; no general natural-language routing or current-turn
semantic enforcement. Previous C01–C06 results preserved.

Next: freeze a small genuinely new synthetic holdout for comparing the
old and compact key/scope wire with matched state/message, preferably
only if meaningful decision utility is expected; measure first decision
validity, exact requested key/scope, direct reply for self-contained
messages, uncertainty, temporary override/remember, second-call count,
retrieved irrelevant keys and final answer. Preflight offline; live
bounded calls require separate explicit authorization and existing
supported transport. No repeat of C01–C06, no provider changes or
loosening validation. Consider simpler one-pass bounded context as
alternative if model-directed lookup remains unreliable. Do not continue
adding protocol layers for their own sake. Production 5b5983bd/v1 frozen;
no deployment, migration or permission expansion; server docs unsynced.


## Paired retrieval wire trial, partial return — 2026-12-03

Frozen new H01–H06 synthetic cases, paired legacy and compact handle
requests against the same independently reviewed synthetic state,
alternating arm order, existing qwen3.7-flash JSON role client,
temperature 0.1 and requested 512 output tokens, at most 24 calls.
New delivery template/recipient and study quiz facts, historical default,
conditional exception and unrelated archive key; no C01–C06 replay.
Compares whole wire alternatives (prompt, catalog and granularity),
not a single causal variable. References separate, lexical marker
scoring only. Driver evals/context_wire_pairs.py at
5f069489361d8a3aaa486293db7b2353844a6c74, blob
6188973fefbd8a00656caf6f93b1e8bb1e4feead, SHA256
8d713ef54cb3882ab5c8de6e8716d33733fcb6a656d41f7f560fc52c26ecf45e.
Preflight b02da4f7-84dc-41e5-9f1a-23f825a3f25b exit0,
workspace /home/ubuntu/synora-context-pairs.Moyn72.
Plan ba0f7e704eb4f8db50af28f036067c6b02b90dc40f7bcc67cdce5a82ead903c5,
reference f0c4768dd9a0db6629a04d30b55e62db2e4a786f123691f577b2b8588721cec9.
Twelve reference first decisions/projections and applicable final
envelopes validated; no grant rejected, zero calls, original core
blobs unchanged.

Live task 2d739790-177d-46f5-8110-929b7afaa588 exit0 is a safely
stopped batch, not full experiment success. Three attempted arms:
H01-legacy and H01-handles both valid direct replies, frozen strategy,
answer markers and remember=false pass, one call each.
H02-handles first lookup completed, second call uncertain; batch
stopped without retry, nine arms unattempted. Score digest
f42893ce7a1ef24d1eaee4a93a703410b177aa2d061a3834e695077a081f09f8.
Claim state/vocabulary unchanged, temporary grant removed,
cleanup check 0, five formal services active.
Score reports only completed arm usage: legacy H01 349+16=365,
handles H01 413+19=432; H02 partial usage omitted by arm scorer.

Read-only ledger check e0a6baa4-2092-4f16-a1ef-62c3ae7b62e9 exit0:
all four call fingerprints verified against frozen first and derived
answer requests, SQLite quick_check, three done and one uncertain.
H02-handles first raw decision revalidated offline using existing
isolated adapter and same snapshot; exact requested key and scope
match reference, required claim present, zero extra keys. Its second
call ledger explicitly uncertain, no final answer available. Total
observed across three completed calls 1180 input +49 output =1229
tokens. Fourth invocation's usage unknown; cannot report complete
batch cost. No raw model text emitted. Exact underlying second-call
failure reason unavailable (driver records uncertainty, does not
persist arbitrary exception strings); do not claim confirmed provider
outage or a particular transport cause. No replay or recovery of
uncertain request. Initial result is useful evidence of one correct
handle-directed retrieval, not enough for comparative performance,
answer quality or general reliability.

Next: avoid endless protocol iterations. Inspect existing safe role
client failure categories/diagnostic support without reading credentials
or recovering discarded details; if no reason can be established,
preserve uncertainty. Optionally freeze a separate continuation plan
for the nine genuinely unattempted arms only, explicitly excluding
both H01 arms and H02-handles; H02-legacy is still unattempted and
may establish a separate reference, not a complete answer pair.
Do not restart original batch or resend any completed/uncertain
request. Keep separate first-stage and final-stage scoring; include
observed completed first-stage usage even if answer is uncertain.
Only bounded authorized existing client calls if meaningful; otherwise
evaluate simpler one-pass bounded context. No production deployment,
migration, gateway or permission expansion. Formal 5b5983bd/v1
frozen; server-side docs unsynchronized.


## Completed remaining paired retrieval arms — 2026-12-03

Identified concrete JSON-mode compatibility defect in H02-handles
answer request: no literal JSON keyword in any message. Alibaba Cloud
Model Studio structured-output docs require this keyword for json_object:
https://docs.modelstudio.console.alibabacloud.com/en/model-studio/qwen-structured-output .
This is a verified precondition violation, not confirmed historical
exception cause (original exception detail unavailable). Fix
c420fde25b131b538f00ac42d1fbbd9a61b73962, handle source blob
45112acbe36674e9025391b1201254b5d9679e8f: explicit JSON wording in
answer prompt only. No validator or production provider change.
Continuation driver 9c8ef47aeae8e9463129def6aadcda7609c50cf8,
blob 8ab8dc86eb40edafe1a3c6ee93349808ffdd5db6, SHA256
f7a560e777f5232c01a42bacee7d9e1ba1d6167ee5403c95fc1208ac2dec8ced.
Read-only verifies old stopped batch, old grant absent, 3 done/1 uncertain,
excludes H01-legacy/H01-handles/H02-handles. SQLite backup of isolated
state into new directory retains same snapshot/identity/time, original
nine remaining first requests exactly equal. Preflight job
d4c14602-6787-4c31-8ab0-f5ba2febb40d exit0, eight affected regressions
passed, JSON keyword checked for first and derived answer prompts,
missing grant rejected, zero calls. Workspace
/home/ubuntu/synora-context-pairs.tTMFHY. Plan
120d7fa668fe6bb0ba6fa60506a844a52b40f146456c3316bfb28f599f384d66,
original reference f0c4768dd9a0db6629a04d30b55e62db2e4a786f123691f577b2b8588721cec9,
max18 calls. Fixed failure-category and partial observed usage retention
added to experiment driver only.

Live task 5302e23c-be03-4d77-96df-2ba2058aa33b exit0,
nine remaining arms returned, eleven calls completed, no retry,
state unchanged, temporary grant removed, five formal services active,
cleanup check 0. Score
bf4162bff618b96aed6a0c642c49b11d9d55d7607ce1fa424da2bfe41481fb34.
H02-legacy correct scope and answer markers, one irrelevant claim;
H03-legacy invalid; H03-handles valid lookup and final reply but
incorrect strategy and answer markers, remember correct; H04 and H05
both arms invalid; H06-handles valid direct reply but wrong strategy
and answer markers, remember correct; H06-legacy invalid.
New legacy 2256+140=2396 tokens/6 calls; new handles
2099+157=2256 tokens/5 calls. Receipt check
e30a454a-8194-43b7-9cd1-94bac173b3e0 exit0, all eleven new exact
fingerprints and completed ledger usage confirmed, observed 4355+297=4652,
original preserved, grant absent, SQLite quick_check. H03-handles
second request succeeded after fix; this confirms compatibility of
that new request, not a replay or proof of prior failure reason.

Combined 12-arm evidence (including original H02-handles correct first
lookup, uncertain final): legacy first valid 2/6, strategy 2/6,
final valid 2/6, answer lexical reference 2/6, retention reference 2/6.
Handles first valid 4/6, strategy 2/6, final valid 3/6, answer lexical
reference 1/6, retention reference 3/6. Extra retrieved claims legacy 1,
handles 0 among observed lookups. 15 attempted calls, 14 completed,
one original uncertain. Total observed 5535 input +346 output =5881
tokens; unknown original H02-handles second-call usage, not complete cost.
Legacy observed 2761 tokens/7 calls; handles observed 3120 tokens/8
attempts including uncertain (not complete cost). H02 final is not a
complete paired comparison; handle answer prompt compatibility fix
between batches disclosed. Tiny synthetic single-sample tests and lexical
markers, not general semantic accuracy or a causal single-variable test.

Decision: stop iterating autonomous lookup wire for now. It improved
valid first decisions and key granularity but did not improve strategy
or reference-matching answers. Next evaluate a simple one-pass bounded
context baseline in a separate detached, newly frozen small holdout:
supply relevant candidate claims with scope and uncertainty clearly
distinguished, allow model to answer and propose retention, without
requiring a separate model-chosen lookup or reviewer. Measure correctness,
current-turn override, uncertain scopes, irrelevant context use,
input budget and actual cost. Preserve deterministic access/claim
boundaries; no fuzzy widening, no automatic approval, no replay of
C01–C06/H01–H06, no additional gateway or protocol subsystem.
Production 5b5983bd/v1 frozen, no deployment, migration or permissions
expansion; server documentation unsynchronized.


## Single-inference bounded candidate-context baseline — 2026-12-03

Stop iterating autonomous lookup protocol. Added detached evaluation
evals/one_pass_context.py at 013c06b90109bde0b66bfd563b574c2e9eb7bb60,
blob e13b976fc9457e29e6e23dde2743a9401654866d. Trusted caller supplies
explicit allowed topics and authorization, read one private snapshot.
Expose active normalized claim groups (not established current facts),
conditional alternatives and attribution, excluding inactive history.
Withhold entire groups for unmapped scopes or conservatively possible
equal/incomparable conflicts. Bound 32 keys and 8192-byte projection,
no silent truncation. Exact snapshot/request digest; finish recomputes
and rechecks authorization. Single JSON reply+remember proposal only,
no lookup, no automatic write or reviewer, no production registration.
The model, not deterministic scope selection, interprets applicable
alternatives and relevance; a known access boundary is not the same
as semantic relevance. No autonomous topic selection implemented.

Fresh seven synthetic holdout cases S01–S07 with inspection and music
facts, corrected default, conditional exception, unrelated archive
fact. Driver evals/one_pass_context_trial.py at
910c84467ec642e702b4a5a90010b3f380fd431a, blob
fa4c0b6e1fc68ced134cedada7444e9a8f18a8d6, SHA256
d48c3c82bd6d71774965a3dff4483605585afe9a25af327c53afd94e791a8b85.
Same authorized small two-topic candidate set for every case (732 bytes
encoded projection), no hidden case reference in model prompts.
Reference marker scoring accepts explicit clarification or labelled
alternatives for ambiguous scope. Preflight
b69838b5-fba6-4cff-b983-e12d3d68716a exit0,
workspace /home/ubuntu/synora-one-pass.J8QLp8.
Plan 4fd9f6c70ea4d1b953fdb0be3404b70c20c9fb3377f0184e3a20c63059d973d9,
reference f75a9980d413a9b5ba0aded54392dab2bed0e6cd9ff28f7204bc1c34a58ba4c2.
Seven reference reply envelopes, active history exclusion, conditional
group, explicit topic filter, denied authority, budget, invalid fields,
changed message pin and missing grant checked, zero calls. Conflict
withholding logic not separately exhaustively tested by this holdout.

Actual live task fb1b0945-c403-43a1-bdbb-36edc27cbcec exit0,
seven qwen3.7-flash JSON calls, one per case, temperature 0.1,
requested max output512, no retries or uncertain calls. Score
fbd188535eac19094693efc772240879f68710c9dcc053d4e14e765d36fcfe24.
All seven final reply envelopes and frozen lexical answer markers match.
Retention proposal 6/7: S05 temporary override answered correctly
but remember=true incorrectly; S06 durable correction remember=true;
other five false as expected. State/vocabulary unchanged; no write,
temporary grant removed, cleanup 0, five formal services active.
Observed 2940 input+213 output=3153 tokens total (450.43/case).
Read-only verification 51f90832-4a69-4207-bc88-dedeaad85ac1 exit0,
seven exact call fingerprints/done receipts/usage, SQLite quick_check,
grant absent. No raw model text output.

Interpretation: promising simpler baseline relative to earlier poor
lookup trials, not a matched causal comparison (different synthetic
messages and state, single sample each, lexical rather than full
semantic evaluation). Candidate content is small and preauthorized,
not automatic relevance retrieval; entire authorized small set reaches
model every time, including irrelevant facts, so cost and privacy
must be reassessed at realistic scale. No deterministic guarantee of
scope interpretation or correct retention. Do not take remember=true
as approval or execute memory writes from this signal alone.

Next prioritize using existing admission and review boundary to
distinguish durable evidence from transient requests without adding
a new mandatory reviewer or per-chat model call. Characterize
one-pass candidate exposure at larger but bounded scale and with
contradictory/unknown scope groups, test no leakage outside explicit
scope. Consider real integration only after source-bound consent,
relevance/budget and retention behavior are validated, not merely
because 7/7 lexical markers pass. Preserve previous results;
do not rerun S01–S07 or old cases by default. No new gateway or
subsystem, production 5b5983bd/v1 frozen, no deployment/migration/
permission expansion. Server-side project documentation unsynchronized.


## One-pass context scale and retention boundary — 2026-12-04

Characterization only, no production implementation change.
New tests/test_one_pass_context_boundaries.py at
a323f700a2d00b14a12b26b7b55d900d7abc07d9, initial job
59aab0a9-040b-42ef-bc6b-f87030bf1e4f exit1: eight tests passed,
one byte-budget fixture failed during evidence admission because its
single observation exceeded the existing 8192-byte source limit.
Consulted operation experience database; split the synthetic observation
into two valid source admissions, leaving candidate byte budget and
assertions unchanged. Final test commit
a7950962d409a78f80b7091edd3e9d7af0d2a5ef, blob
3f932755e598e652cc391afe2560659d40ff7b39.
Actual isolated job 146e25ac-a75f-40e6-a963-605c1f211e20
succeeded/exit0, workspace /home/ubuntu/synora-one-pass-boundary.aiRPJL,
9/9 tests in 0.770s. Existing evals/one_pass_context.py blob
e13b976fc9457e29e6e23dde2743a9401654866d unchanged.
Five formal services active; zero new model/API calls.

Using the real isolated ClaimApplication and VocabularyStore, tests
verify unmapped condition blocks entire logical key while preserving
unrelated key, normalized-equal and potentially overlapping incomparable
scope groups withheld without exposing blocked claim bodies, disjoint
and nested conditions preserved, explicit authorized topic isolation.
24 active keys produce 4985-byte encoded projection; 1024-byte
budget fails closed, 33 keys fails closed, oversized combined
alternatives fail closed. This is an offline size/behavior measurement,
not actual token usage or model accuracy at scale. No automatic relevance
selection, no claim that all larger contexts fit.

Existing source-bound review boundary: synthetic wrong remember=true
is advisory, does not change state. The corresponding structurally
valid permanent replacement from a temporary observation reaches preview
with semantic_quality=not_evaluated; approved=false refuses apply,
using a reply request digest instead of exact approved review digest
also refuses. Trusted fixture explicitly chooses nonpersistent
current_turn/no edits and obtains no_change terminal receipt; exact
replay after reopening is idempotent. Mixed lasting XLSX correction and
temporary PDF request applies only the fixture-reviewed durable change,
retains no PDF candidate, omits expired CSV from current projection.
Snapshot/authorization changes refuse stale finish. These tests do
NOT establish automatic transient classification or a new source-bound
chat consent integration. A wrong semantic proposal could still be
applied if a trusted reviewer incorrectly approves it. Do not turn
remember=true into approval or assume deterministic semantic correctness.

Next: favor one-pass cognition use, characterize a genuinely new matched
small-versus-larger authorized candidate set at the same questions and
state, including ambiguity and temporary requests, only if bounded
live comparison is useful. Separate measured bytes from actual token
usage and lexical markers from semantic accuracy. Reuse existing
source/consent/admission and review boundary; prioritize binding a
reply's advisory retention intent to the original authorized human
observation in isolated chat orchestration before any integration.
Do not add a mandatory extra reviewer, repeat previous paid S01-S07,
C01-C06 or H01-H06, or introduce new protocol layers. Formal
5b5983bd/v1 frozen, no deployment/migration/permission expansion,
server-side project documentation unsynchronized.


## One-pass reply to authorized original observation — 2026-12-04

Isolated orchestration characterization, no production changes.
Added tests/test_one_pass_chat_source.py at
660ee0d10f44579826805bddab095d2e347afcae, blob
ecee18a77a3983c6f35533163fc139ed361f860c. Actual task
b9a05d0b-d224-4437-a371-fc3518015b81 succeeded/exit0,
workspace /home/ubuntu/synora-one-pass-chat.RA6C0Q.
Six new scenario tests passed (1.032s), five formal services active.
Existing one-pass context blob e13b976fc9457e29e6e23dde2743a9401654866d
unchanged, zero external API calls.

Test-only TrialPrivate subclass bridges existing ChatRouter,
PrivateChat request persistence, Runtime/CallLedger and Autonomy.
Original persisted addressed human message and exact authorized room
are checked against the autonomy request; trusted reports topic,
message time and candidate snapshot bind the request. One mock
reply inference produces strict reply+remember; finish rechecks
snapshot and permission; existing router publishes reply and records
autonomy decision, source selection is not write approval.
ChatObservationQueue.capture uses existing source check and immutable
human evidence, not assistant output. Test harness explicitly admits
that evidence event into the existing ClaimApplication, rechecking
queue source authority and requiring exact preview approval. Actual
isolated persistent correction CSV -> XLSX is used by next reply;
expired CSV excluded; repeated route and capture reuse receipts,
rebuild router/adapter does not call model again. Wrong remember=true
for a temporary PDF request is explicitly reviewed as current_turn
no_change, not automatically classified. Inference-time grant
revocation prevents publication/capture; revocation after claim
admission prevents apply; invalid envelope and non-original source
do not capture; uncertain reply is not resent after rebuild.

Limitations: synthetic model responses and trusted fixture claim edits,
not real model semantic/retention accuracy. TrialPrivate is test-only,
uses latest message not full conversation, and explicit trusted topic
not automatic relevance selection. Existing legacy observation queue
is used for capture only with a distinct legacy state target; no drain
or legacy feedback scheduling, intake remains pending in test DB.
The bridge to ClaimApplication is explicit test orchestration, not
durable worker integration or transactional cross-database consent.
Existing publish/revocation race and crash/reconciliation boundaries
are not eliminated by this test. No new approval authority, no
automatic apply, no claim of production readiness.

Next prioritize deciding how to reuse existing durable intake/worker
with a structured-claim target instead of duplicate queues, ensuring
source and decision binding, restart/reconciliation, no parallel
legacy mutation, bounded relevant context. Keep simple one-pass
baseline; avoid new protocols and fixed per-chat review calls.
A larger authorized candidate-set holdout remains useful for relevance
and actual token costs only if separately justified; no repeated
paid S01-S07/C01-C06/H01-H06. Production 5b5983bd/v1 frozen,
no deployment/migration/permission expansion, server docs unsynced.


## Durable structured-claim intake candidate — 2026-12-04

Reuse existing observation intake and claim application tables; no new
queue or schema migration. ClaimApplication transaction-bound _admit
extracted without changing admission semantics at
2891834e4b83121ac058dcadb1ebe960528b6c28, blob
fd562f8c9312acbe2c04824a9d186e4f9690d0ea.
ChatObservationQueue common initialization and versioned intake mode
guard at db32ceca8def13753f3a23002f8a0328cd4b7c73, blob
cc5488793c7549e1bfd367000518ef48b39c172f; legacy policy hashes and
normal behavior retained. New ClaimChatIntake
synora/claim_chat_intake.py 7f334b555e0a9385f30bb1093020ecefa8a8bca1,
automatic authorization reopen fix eb4e408253695fe83b34b7448655353383e6e4fc,
final blob d397cae4abd5bd8aff938ddd259e45f39d897e17. Explicit trusted
policy binds existing chat consent, private identity, dedicated
claim target and source. Versioned policy hash prevents updated
legacy and structured queues consuming one another's observations,
without changing schema. No legacy worker is scheduled by this adapter;
direct external privileged mutation is not prevented by the mode guard.

Existing capture_selected and source checks reused. Autonomous source
requires matching persisted yes decision, generation, original human
message and published reply route; missing autonomy object fails closed.
Explicit manually selected messages retain existing permission behavior.
Claim admission and queue status commit in the same private transaction.
One unresolved admitted item blocks subsequent admissions; existing
claim preview, exact digest and explicit trusted approval are required.
Revocation/expiry causes terminal refusal on drain, no state write.
Existing applied/no_change/rejected public outcome projection can
reconcile private terminal receipts after reopening. All applied
revisions require provenance from this exact queue and selected sources;
no imported genesis seed, policy migration or structured reset.
An applied source later revoked can conservatively block further work.
No additional inference in the candidate queue.

Initial test task f5fa7213-a235-474a-92b7-59de770a56c8 exit1,
eight setup failures (missing reused open method); consulted operations
experience database, fixed fixture only at
5fbd40c1df0040d612293451a7adc3566b04add6,
test blob 3ae70c8db47023f2f23ac6346962dd5e510dc593.
Final task af215f9c-ff94-464c-ad45-773d61a65522 succeeded/exit0,
workspace /home/ubuntu/synora-claim-intake.XDYOsD. Eight new tests
passed (1.650s), nine original claim application tests (0.494s),
nine original chat observation tests (1.213s); total 26/26.
Actual existing serve loop exercised with mock reply and trusted
fixture review. Verify serial admission across reopen, private commit
before public metadata reconciliation, exact application replay,
subsequent reply sees corrected XLSX, rollback after injected admission
exception, concurrent four-drain deduplication, revocation after
admission, missing autonomy/tampered decision, mixed legacy intake
refusal, budget rejection and explicit review digest. Five formal
services active; zero real API calls; no formal state/deployment change.

Limits: no real reviewer/model-generated edit yet; direct existing
ClaimApplication review path, not integrated native vocabulary-aware
review. No durable model reviewer task/uncertain inference recovery
test in this queue. Test-only one-pass chat subclass still latest-message
and trusted topic only; real production configuration and state
provenance on context projection are not integrated. Local transaction
rollback and object reopen tests, not actual process kill or reboot.
Cross-database revocation race remains; trusted approval can be wrong.
Legacy mode guard only applies to updated adapters, not unmodified
old binaries or arbitrary privileged writes. No automatic write approval.

Next: reuse existing native claim inference/ledger and vocabulary-aware
review with one admitted queue item, bind exact source/receipt and
explicit approval; characterize completed and uncertain review recovery
without resending paid calls. Prioritize minimal integration rather
than new protocols, then real bounded end-to-end acceptance if justified.
Do not repeat old paid cases. Formal 5b5983bd/v1 remains frozen,
no deployment, migration or permission expansion. Server documentation
not synchronized.


## Native proposal and vocabulary review on durable chat intake — 2026-12-04

Reuse existing NativeApplication/CallLedger and VocabularyNativeReview;
no additional queue, schema migration, protocol, provider, or model role.
VocabularyNativeReview transaction-bound _apply extracted unchanged at
36ee1fbb05eff3fe426008158d44cd453388a636, blob
47d70783787bc165ae3ff26cb72ccd37bf4c125b. Opt-in native mode of
ClaimChatIntake at 1b601b728bd9c8c4eafea75c330cb52e16baf37f,
blob da3201e64b6a9056784e60cb37880ae19d1e68d2. Exact private
vocabulary identity/store and native prompt variant enter policy binding;
manual mode hash unchanged, mode changes with existing intake refused.
Manual preview/apply refused in native mode. Native status reads
existing call/admission metadata. Explicit trusted transport and model
grant required for infer_native, exact chat source and admission
rechecked by existing native adapter; no inference scheduled automatically.
Native preview and apply reuse vocabulary-aware review and exact digest
in intake transaction, explicit trusted approval still required.
Explicit discard can terminally reject a not-started, returned or
uncertain review, retaining native ledger; pending call requires separate
reconciliation and cannot be discarded by this API. No automatic resend
or claim of known provider-side outcome. Existing source revocation,
queue expiry, serial admission and outcome projection retained.

Tests/test_claim_chat_native_intake.py at
00aefe47f2a6ae391cfea7d89aa53174aaa66738, blob
c30566150072e78a88eb661a4e8ffe9a2d368438. Actual isolated job
dbca2e9d-b87c-4ca2-b38f-95ec1b8e42e8 succeeded/exit0, workspace
/home/ubuntu/synora-native-intake.fSCyEz. Seven new tests passed
(1.665s), eight original intake tests (1.611s), nine vocabulary
review tests (0.697s); total 24/24. Real isolated SQLite and
existing chat routing with synthetic model responses and trusted
review decisions. Verified exact original human observation in native
request, one completed call reused after reopen, exact review receipt
replay, public outcome reconciliation, subsequent reply uses corrected
claim, unknown vocabulary blocked and existing result reused after
approved vocabulary extension, stale approval rejected, invalid
envelope cached but not applicable, no manual bypass or policy switch,
denied model grant, revoke during inference, temporary no-change
receipt, uncertain no resend and explicit discard preserves ledger
and allows later source, pending reservation blocks resend/discard.
Five formal services active, zero actual external API calls, no
production deployment or data/config/permission change.

Limits: synthetic native responses and explicit trusted approvals,
not real semantic quality, automatic retention or a durable automated
review scheduler. The source grant and request pin reuse existing
application-layer checks, not an atomic cross-DB revocation guarantee.
Object reopen and injected timeout/pending tests, not actual process
kill or provider outage. Pending reservation needs existing/manual
reconciliation; no new recovery tool, no automatic uncertain resolution.
The no-change fixture does not establish reliable temporary classification.
Vocabulary mode guard is an application boundary, not protection
against privileged direct writes. Production one-pass reply and real
native transport not registered.

Next: stop adding local protocol layers. Prepare a small, fresh,
explicitly authorized isolated end-to-end real model trial, using
existing supported one-pass reply transport and native claim
transport, actual persisted original message, retention proposal,
source-bound admission, real generated edits, explicit semantic review,
terminal receipt and subsequent reply. Use limited new cases, record
real usage and fail closed on uncertainty; do not resend prior paid
cases or silently approve model proposals. If native transport cannot
be safely isolated without production interference, preserve that
blocker and use existing verified isolation only. Formal 5b5983bd/v1
frozen; no deployment, migration, permission expansion or new gateway.
Server-side project documentation unsynchronized.


## First real one-pass chat to durable native intake — 2026-12-04

No new production protocol or worker. Read-only transport capability
check e402ca57-46e8-4dd6-9528-d1c7ba383c1b exit0: existing role client
fingerprints unchanged; configured review role is Qwen qwen3.7-flash
openai_chat, not DeepSeek. Existing shared gateway only supports its
fixed reply envelope; previously verified strict native DeepSeek host
probe uses a maintenance-only credential-owner path. No verified
independent native transport without interfering with formal services
was established this round. Do not bypass peer/grant checks, inspect
credentials, or stop services to force this experiment. Operation
experience database consulted. No native call attempted.

New detached evals/e2e_chat_intake_once.py at
391e6ec22d8adffe55a9dcd147a118e7dd0446ba, blob
d5f2e05ccb0bdc4bd6ecf27907075371cdef5c86, SHA256
3627ca7f9d7bc8417db05e2ab642b5f90d1f9f0adbc8d9b6e1e3e6e027a4c1b2.
Fresh synthetic message asking to remember weekly-report code 雾松64;
no real user information. Empty dedicated isolated claim target,
reports vocabulary and explicit synthetic two-member room authorization.
Reuse existing test-only TrialPrivate bridge, ChatRouter, Autonomy,
ClaimChatIntake native mode, CallLedger and existing Qwen client.
Preflight a1c4a41a-7ff7-48cb-bc3b-25144bdd9463 exit0, workspace
/home/ubuntu/synora-e2e-reply.UJrZTI, plan
ab90e81a95cf458e18635812a1fd4155da3b1714c40afcf269adbef00916db40.
Frozen exact reply request, one-call cap, no selection before reply,
initial revision1, no-grant refusal and existing client capability,
zero calls.

Live and readback task e7ddbe18-6f56-4082-863e-d344da81000e exit0:
one actual Qwen call, reply published, decision yes, correct answer
marker, original human evidence exactly bound, durable intake admitted,
native request frozen with existing fingerprint, native not_started.
Replay same chat event did not call again; rebuild verified private
request fingerprint, done reply ledger, original source and native
request on disk, SQLite quick_check, state revision1 unchanged.
Observed usage 345 input +33 output =378 tokens, zero native calls.
Result digest
cced10559b921b3d27fc4a8c1966860347e564b105a95e971fda39e78ee2750a.
Temporary grant removed, cleanup0, five formal services active;
no formal state, configuration, permission or deployment changes.

Limits: one synthetic real reply, marker-level answer check only;
not full real cognition loop or semantic generalization. The actual
admitted source and frozen native request await native inference.
No generated native proposal, semantic approval, application or
post-application real reply yet. Existing source TTL 3600 seconds
may expire before later continuation; recheck actual source authorization,
expiry, request fingerprint and ledger, never extend TTL or replay
chat to pretend it is the same valid task. If expired, preserve receipt
and close it using existing boundary; only a separately justified fresh
synthetic trial may follow. No production deployment. Formal
5b5983bd/v1 frozen. Server-side project documentation unsynchronized.

Next: choose only a verified, explicitly authorized native transport
that preserves production isolation; if none exists, report actual
blocker rather than extending protocol experiments or repeatedly
calling Qwen. Reuse the original admitted task if still valid; review
actual native proposal before any isolated apply, then validate
subsequent reply and persistent receipts. No automatic approval,
no raw credential access, no unapproved production maintenance,
no retry of completed or uncertain paid calls.


## Exact original native continuation staged — 2026-12-04

Original isolated E2E source rechecked in task
0ccf7b0f-9f39-4d32-adbe-f1d0eba3ea52 exit0: admitted, remaining
TTL 3238 seconds at check, original authorization valid, nonterminal,
one done room reply only, original reply grant absent, frozen native
request and fingerprint exact, five formal services active.
Operation experience entry 424449fe-6124-81fd-88f3-e87f51f152e9
and prior native maintenance evidence checked. No independently
verified DeepSeek strict transport that leaves formal services
uninterrupted established; previous verified path requires a
separately approved maintenance window. No credential inspection,
gateway bypass, or service stop.

Prepared fixed continuation evals/e2e_native_resume.py commit
dbf2a8af429ca88cd816eca382de22f3385172ba,
blob cc5ef8d98a661b60d54d86a1928d1040dc5770d8, SHA256
3daa62931c24d18b6583f5e07613b5742a1690bfa074b48c7756c17401d7a155.
Reopens exact original isolated task, checks original plan/reply
and native request digest, original observation, source/admission,
revision1, current authorization/expiry and sole completed reply
ledger. Only fixed DeepSeek model, original request and independent
grant accepted, exclusive attempt marker, one transport invocation
maximum, existing native ledger, no application or automatic approval.
No production registration or new transport introduced.

Actual preflight f890c71b-0781-461e-976f-7be596fea3ae exit0,
workspace /home/ubuntu/synora-e2e-native-stage.tDitiV:
original source valid, frozen native plan digest
501ebe929ec204d9946255dc2d9b6bbbbc19ab039b971387304ea2b6144cec1d,
no-grant refusal, native not_started, zero new API, five formal
services active. This is a readiness check, not an exercised real
native inference or proof of safe independent transport.
Original TTL unchanged; recheck at any subsequent execution.
Do not repeat original paid Qwen reply. Next step needs an
explicitly approved existing maintenance path or verified
noninterrupting native transport. If neither is authorized, stop
rather than repeat preflight or add protocol layers. No production
changes or deployment. Server-side project documentation unsynchronized.


## Original native maintenance attempt and restoration — 2026-12-04

User continued after maintenance authorization question. Reused original
admitted task and fixed continuation, not previous paid reply.
Read-only host/entry/DB layout checks b307fc6d-5178-4801-b42a-8c07c93d7f81,
2f4ba640-0818-472b-acc8-f9af1361122b and
eeef91de-8eb9-46a1-bfbc-c6b303d36670. Original host SHA256 matched.
Historical root-level staged artifacts absent, history driver GitHub path
404; did not assume original maintenance command was recovered.
Staged host derived using existing prepare_host, only runner import
changed to evals.e2e_native_resume. Job 97439ace-83e5-44e5-9d92-d60810a5cadf
exit0, staged e2e-host-once.py SHA256
e475213a178bfc55dfde3b1d5a1a9fb6324c71dc13a49b892e68b20d2d5cb0f8,
original source valid, no calls. No credential value output.

Actual authorized maintenance 5c591b0a-6d9a-4dd5-a9f9-a797614d3b52
exit1, original source valid before and after drain, four SQLite backup
integrity checks passed, backup directory
/home/ubuntu/synora-chat/data/e2e-native-before.nEr9B8.
Stopped Synora web/worker and yuexi-core; temporary root grant and
runtime one-shot override with reviewed host bind mount. Host startup
failed; restoration trap returned RESTORE_CHECK=0, five services active,
grant/override absent, original host hash unchanged. No deployment.

Readback 1b2818c3-2407-4aa4-b047-95b05055cea7 exit0: no native-started
or native-result receipt, only original room-reply done ledger row,
revision1 unchanged, isolated SQLite quick_check passed, original task
still valid at check. Fixed category diagnostics
34869659-8990-4f85-871b-1c96607f8f55,
a1676b8a-8890-4fcd-9434-907d7ee24a99,
7f61bc77-6595-4570-be17-3c2c25e07242 and
afb5630e-721c-40e9-b5ab-a5ed0b7204d8 verify KeyError at staged host
line234: existing os.environ model selector DEEPSEEK_MODEL absent.
No native transport invocation, zero new tokens, not uncertain
provider-side inference. Current unit reports no explicit EnvironmentFiles
or Environment declarations (021210b0-bfcd-4404-8b78-0ea378c3011f);
the original exact maintenance initialization was not recovered.
Do not guess credential configuration, read credentials or simply add
a model variable and risk consuming the one-shot receipt with a missing
credential. No further maintenance attempted.

Restoration readback initially unable to open root-owned private backup
as ubuntu (01722853-4e9e-4ed3-b1da-ece0ccd2fc79); kept permissions unchanged,
root read-only check b1c3adb4-e474-4bd5-a504-a206b276d75e exit0:
all four live and backup integrity checks OK, private cognition,
DeepSeek and Qwen receipts match backup logical digests, public DB
differs after restart. Table-level diagnostic first failed on WITHOUT
ROWID table (b7fb3bd8-cd7d-458a-88c2-329b9e5d8c64); corrected digest
ordering without rowid, 7915b821-e6b8-41fd-9075-c9f8ec552d89 exit0:
only chat_live changed from 0 to 1 row. No data rollback, no claim
of completely unchanged public DB; exact cause of chat_live change
not independently established. Five services active and temporary
permissions/override absent. Original paid Qwen call not resent.

Next: stop further downtime until the actual existing approved
credential-owner initialization path can be verified from prior
authorized artifacts/owner configuration metadata, without retrieving
secret values or widening permissions. Prefer noninterrupting supported
transport. Original admitted task TTL unchanged; recheck before any
future invocation, close expired task through existing boundary rather
than extending it. No need for more protocol experiments or repeated
preflights. Formal 5b5983bd/v1 unchanged; server-side project docs
unsynchronized.


## Original launcher recovered; maintenance submission blocked — 2026-12-04

No further executed maintenance or model inference in this turn.
Read-only task 905b9c76-2551-4ccc-96e1-9d8c0e008951 exit0 located
the actual existing yuexi-core service launcher
/usr/local/lib/yuexi-core/launch.py, not direct server.py execution.
Recovered historical staged host at
/home/ubuntu/synora-discovery-pairs.kY4r0o/real-pairs/host-once.py
and historical manifest in the same directory.
Task b0ab2f16-833a-4472-b434-9a3c1c5d1493 exit0 verified launcher
SHA256 934e1eba2d7de267a2104da69b165d814022828a6902bd75dadd90330317f485,
historical host SHA256 189c0400c6623f19d85526466ce7515d37e8786224d7296cb266eaade6412d92
matches historical record, new/old non-main AST identical, each
has one probe invocation. Original source still valid and native
not started at checks. Structural check 6685780d-5be7-4aa2-b4b4-f18d30bc23e1
confirmed existing launcher loads allowlisted settings into environment
before runpy dispatch to server.py. No actual configuration values
or credentials exposed. This accounts for prior missing model selector
when direct server.py was substituted for original ExecStart.

Offline synthetic check a6df3be0-bbc5-41fe-b06d-5341d73fd065 exit0:
executed only extracted existing settings loop and dispatch with
synthetic settings, fake environment and mock run_path; initialization
before dispatch verified, no real settings read, zero model calls,
original native plan unchanged and still valid, five services active.
Does not exercise full real credential-owner initialization.

A revised maintenance submission intended to preserve original ExecStart
while retaining prior bounded isolation and restoration was blocked by
the tool's safety check; no job ID or execution receipt returned.
Do not bypass or resubmit that blocked operation. No successful native
inference, semantic review, claim apply or subsequent reply claimed.
Do not imply corrected maintenance was executed. Source TTL unchanged;
latest valid check is historical. No deployment or production change
confirmed in this turn; formal release remains frozen.
Next: preserve existing receipts and recover only through a supported,
authorized execution path. If the original source expires, close it
under existing boundary; do not extend TTL or resend completed reply.


## Detached native capability contract checks — 2026-12-04

Owner review proposal 977bd555d6f6be330887831eee4d78d097ec6ff1.
Pure candidate synora/native_transport_contract_review.py, final
56fd94ca781b5f610cc6c672581f2e7de226c728, blob
72ab364ce5692b2c2c3a9f51b93e7d01182fd405; tests blob
f3063f6195ce0eb256782af90a72801d50c8dccc. Exact request check
uses existing trusted case/request builder and bounded UTF-8 JSON,
duplicate key/nonfinite rejection and canonical key order comparison
that distinguishes boolean and numeric types. Returns reconstructed
request, not caller-owned object. Trusted case and variant must be
supplied independently; this is not source authentication or a grant.
Result inspection reuses existing native decoder and numeric usage,
retains invalid vs no_change distinction, produces proposal data only,
explicitly not applied or semantically evaluated. No endpoint,
transport, credential access, registration, dispatch or permission
changes. Existing gateway and native application unchanged.

Actual isolated task efc927a2-3c5c-42bf-b160-d6e0c0015e96 exit0,
workspace /home/ubuntu/synora-native-contract-review.ZDteYZ:
9 new pure synthetic tests (0.011s), 9 original native contract tests
(0.005s), 18/18. Verified reconstruction, parameter/schema/prompt/
observation/scope/variant substitution refusal, invalid JSON bounds,
duplicates, numeric usage allowlisting, invalid/no-change distinction
and no implicit approval. Five formal services active. Zero real API
calls. No work on the outstanding original trial or previous blocked
maintenance. No authorization, peer, grant, production transport or
restart acceptance established by these tests.

Remaining gate: separately reviewed owner capability and supported
release; do not register or activate a route to achieve the blocked
maintenance effect. No new protocol iterations required by this
result. Original source TTL unchanged; prior lifecycle receipt is
historical. Formal release frozen, no deployment.


## Detached contract and existing intake lifecycle integration — 2026-12-04

Tests-only commit 30c6e91ef2bab9fcfe84d07eaadae7bdd76cb315,
tests/test_claim_chat_native_intake.py blob
5d6eb995ebb1738fa47472a5d94e357942dbe879; existing pure contract
blob 72ab364ce5692b2c2c3a9f51b93e7d01182fd405 unchanged.
Two new synthetic lifecycle scenarios use the real isolated persisted
source and native request builder: check fixed contract reconstruction
against the authorized admitted snapshot using a mock transport,
inspect result without implicit approval, deny a cached inference
request without its independent model grant, reject application and
inference after simulated source expiry, drain the expired item
and retain the original done ledger and unchanged claim state.
A separate test admits two sequential distinct human observations and
rejects cross-source request substitution; second native call remains
not_started. This is not cryptographic source authentication or
real transport authorization.

Actual task cf456ae0-6f8e-41b0-952f-cbcc5f746ab5 succeeded/exit0,
workspace /home/ubuntu/synora-native-contract-integration.wfYD9N.
9/9 native intake tests (2.209s), including two new, and 9/9 detached
contract tests (0.011s), total 18/18. Five formal services active,
zero real API calls. Existing application, gateway, permissions and
production code unchanged. No original pending trial modification,
no rerun or bypass of blocked operation. No new capability registered.

Stop additional synthetic contract iteration: the remaining blocker
is a supported, independently authorized real model-owner transport,
not this local lifecycle or schema. Owner review proposal remains
unimplemented, and actual identity/grant binding and supported release
are not established. The original pending task's last TTL report is
historical; do not extend or reuse expired consent. No deployment.

# Adaptive intelligence: design boundary

Audit base: b570f78 (main, 2.2.0 with reviewed word-pair proposals). No root AGENTS file.
The public Markdown /chat and deterministic /collaborate paths must never see owner records.
Private bearer authentication, synchronous worker dispatch, SQLite transactions, UTC revision
snapshots, entity scope, literal origins, content-free audit, explicit provider disclosure,
version-10 portability and the three approved effect tools are the compatibility boundary.

Missing at baseline: a no-lookup routing decision before retrieval, a distinct answer utility
filter, evaluation of interruptions and unnecessary recall, choice outcome modelling and
an interactive view of those decisions. Do not reinterpret retrieval score as factual confidence.
Keep new functionality local, opt-in and measurable independently from legacy behavior.

## P1: bounded local history

Private chat, ask, agent.ask, retrieve and verify accept optional nested history controls.
Omitting history preserves the v2 contracts. With history, recall is local, not a generative
model: NO_HISTORY returns an explicit skip, SESSION_ONLY echoes the current instruction without
learning it. Write commands are still separate local proposals. The adaptive policy sees only
request features including task, cost, scope and dates. A learned toy logistic model trains
on separate feature examples; a trusted Python scorer can replace it without reading records.
The HTTP model policy fails closed without a scorer. Never and use_memory=false preempt lookup.
Always/existing are comparison policies, not recommended defaults.

Only confirmed current-owner or selected-project records can compete. A preference key plus
optional @situation suffix selects an override. Apply UTC validity, confidence, project then
situation precedence; resolve a same-slot disagreement by clarification. Use known_at for
historical revisions, as_of for validity. No transcript mining. Re-run selection before claim
emission. Metadata contains counts, categories, scores and declared confidence, not excerpts.
Resolve a confirmed project alias only after the gate; ambiguity never falls back to another
project. Use the legacy path for non-project aliases, interval queries, documents, relationship
expansion and accountability questions.

## P2: ranking, corrections and provenance

HybridIndex reconciles an ephemeral record set between drafting and verification. It removes
ineligible records, checks revision, text and equivalent groups, fuses bounded lexical/BM25/
subword cosine rankings with reciprocal rank fusion (k=60). Approved bilingual pairs expand
record words. The hashed encoder is orthographic, not learned semantic understanding. A local
encoder and reranker are injectable. Vector-only hits cannot authorize statements. Whole
values, not paraphrases, fit the final budget. No index survives a request.

Decision observations are validated JSON in ordinary pending decision entries with unique
decisions.v3.* keys. Confirmation, deletion, editing and export use the original lifecycle.
Feedback creates another pending revision. The ranker filters target ID, project, observation
and occurrence cutoffs, sensitive data and later feedback. Hard exclusions are separate from
soft constraint overlap. Confidence is a margin heuristic; ranking never writes a memory.
Learning signals quote an owner's feedback, correction, project update or an exact completed
task title. Duplicates cannot raise confidence. Unknown is not estimated as certainty.
The same learning policy restricts candidate capture. Use existing review, exact consolidation,
retention and forgetting. Timeline is an owner inspection of reviewed revisions, not authority.

## P3: owner-only delivery and effects

The owner explicitly pulls an inbox scan. Derive local events from current rows, evaluate
conditions and a rolling 24-hour quota under BEGIN IMMEDIATE, then persist bounded fingerprint
receipts and policy in workspace/inbox.v1. No background workers, OS notifications, provider
calls or execution permissions. Mutations bind owner ID and inbox revision. Same start/end
disables quiet hours; offset is fixed at configuration time. Feedback applies to the latest
delivery for that event revision. Only reset of the entire workspace clears local settings.
They are intentionally absent from portable archives; re-enable on another installation.

Registry metadata describes three existing transactional effects, not an arbitrary plugin
loader. Planning and execution recheck capability and scope. Optional task priority and
same-project prerequisites are part of the reviewed payload. Validate result and guard
elapsed time before commit; SQLite progress checks are cooperative, not a process sandbox.
Knowledge, choice estimates, timeline and learning are typed private routes, not execution
authority. The client opens these views only in the unlocked workspace and releases requests
on unmount. Evaluation is a checked-in snapshot generated exclusively from fictional fixtures.

## How to exercise the branch

Use [private setup](PERSONAL.md) in an isolated directory. Keep public mode off the path
to the owner database. No new environment variables, credentials or services are required.
Access the private HTTP API with the same owner bearer token; examples below are request
bodies relative to `/api/v1/personal`. The default private UI leaves adaptive mode unchecked.
Switching the public page language does not trigger a second private fetch.

1. Add and confirm a preference for `preferences.language`. Correct it using existing edit
   and revision-bound review, or confirm an explicit replacement. A changing value on an
   old revision is marked historical; supersession is a separate relationship. A valid
   `preferences.language@lab` takes precedence in the lab situation, but not globally.
   An end date limits validity, not retention or automatic destruction. Use the original
   erasure and retention controls for that. An expired override does not reactivate a
   superseded record. Keep temporary overrides in their own scoped slot.
2. POST `/ask` with the following body. Add a project ID in `entity_id` or use
   `entity_alias`. Use `as_of` for the world state, `known_at` for the record snapshot;
   both are timezone-aware. If omitted, both default to now.

   ```json
   {"question":"What language do I prefer?","history":{"preference_key":"preferences.language","situation":"lab"}}
   ```

   For `/chat` the project field is `project_id`. An explicit `history.instruction` such
   as "Use Java this time" overrides adaptive recall for just that turn. This is an
   acknowledgement, not an assignment solver. Chat turns are still recorded; `use_memory`
   governs recall, not transcript storage or explicit remember/correct commands. The
   private timeline displays reviewed preference revisions (newest 200). Rejected evidence
   is reported by reason/count rather than exposing excluded text. The owner can inspect
   cited paths and edit in the existing memory explorer.
3. POST `/decisions`, then confirm the returned pending entry at its expected revision.

   ```json
   {"context":"Prototype storage","alternatives":["SQLite","Postgres"],"selected":"SQLite","rationale":"A single offline file","timestamp":"2025-03-04T09:00:00Z","constraints":["offline"]}
   ```

   GET `/decisions` and `/timeline` accept optional `project_id`. Both exclude sensitive
   data. POST `/agent` as below, or send its inner request directly to `/decisions/compare`.
   The typed result is a recommendation or abstention, never a confirmed choice or action.
   To backtest, specify `before` and `target_id`. The random control is deliberately
   ungrounded. `use_memory:false` forces abstention without consulting the corpus.

   ```json
   {"intent":{"kind":"compare","request":{"context":"Prototype database","alternatives":["Postgres","SQLite"],"constraints":["offline"],"method":"weighted"}}}
   ```

   POST `/decisions/{id}/feedback` with expected_revision, outcome (positive, mixed,
   negative) and note; reconfirm before use. POST `/learning/signals` with origin, key,
   kind, quote and optional project_id and until. A completed_task must also carry its
   current task_id and task_revision. Other signals are owner attestations, not independently
   verified observations. A model response has no eligibility as a new signal.
4. GET `/inbox`, POST `/inbox/policy` with owner_id, revision and policy, then POST
   `/inbox/check` with the latest owner_id and revision. A check is pull-only; viewing
   settings does not deliver. POST `/inbox/feedback` with that envelope, id and feedback.
   The inbox stores at most 500 receipts and 2,000 dismissed fingerprints. The full
   dismissal list requires a workspace reset to clear in this prototype. Do not erase
   a workspace just to clear receipts. Muting a project affects delivery, not erasure.
5. GET `/tools/registry` for effect schemas and `/agenda` for the non-sensitive, read-only
   task report. Ready tasks precede blocked and completed tasks; equal deadlines are
   flagged, not interpreted as full calendar overlaps. No external calendar sync. Use
   [agency](AGENCY.md) for preview, permission, approval, cancellation, retry and rollback.
   A task may specify priority (high/normal/low) and up to eight same-project dependency
   IDs at creation. The UI selects one. Completion rechecks prerequisites. Undo dependent
   effects first. Erase downstream task outputs before prerequisites. Source revocation
   also blocks a previously approved but unexecuted plan bound to that source's memory.

## Storage, migration and downgrade

No new tables or destructive schema upgrade; SQLite user_version and portable export
version remain 10. Native imports 6–10 still use the existing review/digest and empty
destination transaction. New task fields live in JSON, default values are omitted and
import rejects cyclic, dangling, duplicated or cross-project edges and completed work with
open prerequisites. Optional fields can be rejected by strict v2 readers. Do not open an
upgraded workspace containing extended tasks with an older binary. Back up the stopped
workspace before testing; roll back by restoring that backup, not by editing user_version.
Inbox settings and receipts are local, not portable. Approvals remain inert on import.

Deletion of a record removes its revisions from eligible historical reads. Revoked sources,
rolled-back task captures and detached sources do not re-enter adaptive retrieval via
known_at. The legacy transcript, independently reviewed copies, outputs, archives and
external backups have separate erasure scopes. A query about record history is not a
purge of those copies. No new provider disclosure path or persistent vector cache exists.

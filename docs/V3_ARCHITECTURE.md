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
Use the legacy path for aliases, interval queries, relationship and accountability questions.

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

# Episode turns · frozen evaluation design

Separate the personal retrieval route in 1bb2bda (also test it unchanged in
3ab097d), the new Atlas view in 3ab097d, and its successor. No hosted models
or private data. This is a designed transfer diagnostic, not a public
leaderboard, a human benchmark, or a measure of unrestricted answer quality.

* 24 procedural worlds, same pairs of interleaved dated series in two
  languages, nine turns each. A world, not a turn, is the resampling unit.
  Each journal row has one hashtag and a random value; one occurrence per
  topic per UTC day. Question semantics, series and seed wording are visible
  to the developer. Freeze one independent surface draw per turn from local
  mlx-community/Qwen3-4B-Instruct-2507-4bit (50d427756c6b1b2fe0c0a10f67fbda1fc8e82c1b),
  with no app, answers, previous completions, selection, repairs or retries.
  Run the blind draw only after freezing the solver. Keep every utterance;
  drift or lost constraints are counted against intended semantics. This tests
  wording transfer, not unseen task programs. The edition's questions.json,
  not re-sampling, is normative.
* Primary: exact first episode (tag + occurrence day) on both steps, resume
  after a topic switch, two-entry jump (192 turns). Secondary: include the
  opening ordinal and dated switch (288 total); gap requires BOTH endpoints
  in anchor-first order and the calendar day difference; weekday requires
  ISO weekday AND right witness. Missing-day queries require no direct event
  (even an abstention counts here). Overall includes all 432. Also report
  full chains and language counts. No teacher forcing, hints or gold state.
  Report fixed/harmed and paired world bootstrap 95% intervals (4000 draws).
* Previous personal route: normal AskRequest & first answer evidence, owner
  scope. Atlas: first archive result. Carry: prepend last mentioned topic to
  untagged turns before old Atlas retrieval. Solo: new resolver, no prior
  bookmarks. Thread: round-trip its own bookmarks only. No inference from
  opaque IDs or from answers in the test harness. The old routes have no
  numeric gap/weekday result; the primary comparison deliberately excludes
  these new operations and excludes the missing-day controls.
* Independent calendar transfer: use Microsoft [Recognizers-Text DateParser](https://github.com/microsoft/Recognizers-Text/tree/da7edcff59f669b2a460ab9d400e36298f0d658e/Specs/DateTime)
  Chinese and English files pinned by SHA-256. Every unique (original Input,
  reference day) with one result and an identical future and past date,
  including flagged unsupported examples. Score the exact date on the FULL
  input, not the annotated span. No custom per-dataset normalizer; no
  adaptation after unsealing. Inputs/labels stay outside Git; this tests
  the date primitive, not the other recognizer tasks or end-to-end QA.


Frozen questions.json SHA-256: `aba20cf61321ec71cb6f44e44b363a6a3518c5d6ccfff0283f0a4a30ca48f557`.

Pre-unsealing amendment: also ablate the stack to one topic ("one"),
score primary and arithmetic by language, and initialize the first bookmark
list as empty rather than null (caught during the seed run).

## Replication B (specified after grading A; not a replacement)

Round A exposed severe speaker drift: on steps, gaps, jumps and weekday turns
with no hashtag in the input, 98/120 English outputs added one and 35 added
a 20xx year. Keep A in full. With backend and web fixed at 1f69841, draw
once more on **24 other topic pairs**, new calendars, different chain order,
a dated opening, a weekday read before the switch and an ordinal switch
before the gap. Use the same independent model, temperature and sampling
settings but seed 120435 and a generic paraphrase prompt with one unrelated
example, no mentions of dates/tags. No cleaning, retries, post-selection,
weight changes or software changes to the resolver between these two
evaluations. Same endpoints, scorer and clustered intervals. Two different
diagnostics; do not pool, subtract or interpret their difference as a
software gain. Check the seed wording only for evaluator sanity.


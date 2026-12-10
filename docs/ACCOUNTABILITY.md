# Accountability questions / 可问责的回答

The [roadmap](../ROADMAP.md#what-success-looks-like) sets one long-term test: an owner can ask
what the twin knows, where that came from, when it changed, what it is uncertain about, why it
answered or acted as it did, and whether a record can be corrected or deleted, and receive clear,
inspectable answers. The private workspace answers all six from confirmed records, and the
"or acted" half from its own [action log](AGENCY.md). No model is called, nothing is written,
and the same privacy rules apply as for any other question.

## Try it / 使用

In the [private workspace](PERSONAL.md), use **Private chat**, the workbench's
**Ask with evidence** form, or the CLI from the repository root:

```bash
PYTHONPATH=backend .venv/bin/python -m app.agent_cli ask "What are you uncertain about?"
```

| Question | Route | The answer contains |
| --- | --- | --- |
| What do you know about me? / 你了解我哪些信息？ | `profile` | Every confirmed owner record, with its belief state |
| Where did that come from? / 这是从哪里来的？ | `provenance` | How each record was entered, when it was first recorded, its revision and last review |
| When did it change? / 它什么时候变的？ | `changes` | Each revision event, the earlier confirmed value, and the record it replaced |
| What are you uncertain about? / 你不确定什么？ | `uncertainty` | Disputed, inferred, outdated and low-confidence records, and how many candidates await review |
| Why did you answer this way? / 你为什么这样回答？ | `explanation` | How the question was read, why each record was selected, and what was left out |
| Why did you act this way? / 你为什么这样做？ | `actions` | Each recorded action: who asked, under which permission, on which memories, who approved, what it changed, and the command that undoes it |
| Can I correct or delete it? / 我可以更正或删除它吗？ | `control` | The exact review commands for each record and what deletion does not remove |

The roadmap's own wording, "Why did you answer or act this way?" (你为什么这样回答或行动？), gets
the `explanation` answer followed by one line that counts the recorded actions by state.

Name what you mean to narrow an answer: "Where does my current project come from?",
"When did my role change?", "How sure are you about my birthplace?", "Why did you say I live in
Berlin?", "How do I correct my name?". A question that only points back ("that", "it") is
answered for the owner's whole profile, because `ask` keeps no conversation and private chat
does not replay its transcript. For actions, name the tool family or words of a title: "Why did
you create that task?", "What did you do about the venue?", "How do I undo the demo task?".
A question that only points back lists the five most recently changed actions.

Callers can also select a route explicitly with `intent`; the question is then the topic:

```bash
PYTHONPATH=backend .venv/bin/python -m app.agent_cli ask "my role" --intent changes
```

## What each answer is built from

Every accountability answer starts with ordinary [personal retrieval](PERSONAL_RETRIEVAL.md) of
the records the question is about, so subject scope, aliases, time, sensitivity, confidence and
budget limits are identical. The current values are the answer's claims and pass the same live
verification. The route only changes how those records are described.

- **Provenance** reads the record's stored source: entered directly, captured from a chat
  message, restored from an earlier revision, or learned from an approved source, named with its
  kind and ID. The exact excerpt and offsets remain under **Inspect provenance**. A
  record edited by hand is reported as entered directly, because its text is no longer the
  source's text.
- **Changes** lists the record's revision snapshots, newest first. An earlier confirmed value
  and a record it replaced are returned as `context` evidence with belief `outdated`, so they
  are never claimed as current facts. Asked about everything, only records that changed are
  listed and the rest are counted.
- **Uncertainty** covers the whole workspace, including records about other people and projects.
  A record is uncertain when its belief is not `known`, when retrieval finds two accepted values
  for the same field, or when its declared confidence is below 0.5. Pending candidates are
  counted, never quoted.
- **Explanation** reports the route the inner question took, the subject it resolved, the
  deterministic match reasons for each record, and the number of pending and superseded records
  that were not used. It describes selection, not a model's reasoning: there is none.
- **Control** prints the `agent-me memory edit` and `memory delete` commands with the record's
  ID and reviewed revision, or one template when the whole profile is listed. It never performs
  them. "Can you forget that?" is answered with how to delete, not by deleting.

### Actions

The `actions` route does not read memory records. It reads the plans and stage events that
[local agency](AGENCY.md) already stores, and reports for each plan what the roadmap's agency
workstream asks to be traceable:

```text
tasks.create: Rehearse the demo (completed) [action/1f0c…@3]
  intent: you requested this action 2026-12-10 10:00 UTC
  permission: tasks.create permission revision 2, data label private
  basis: goals.current: Finish this month's demo [memory/8a41…@2]
  approval: you approved this exact plan (digest e517e0c5b4f8…) 2026-12-10 10:01 UTC
  result: created task 129a… 2026-12-10 10:02 UTC
  undo: agent-me action rollback 1f0c… --yes (reverses exactly this effect; refused if the output has changed since)
```

IDs are shortened here; an answer prints them in full so the commands can be copied.

- Each action is one piece of `action_record` evidence. Its value is the title and the plan's
  current state, and its path carries the plan revision, so a claim drafted before the plan was
  approved, executed, cancelled or rolled back no longer verifies.
- **Basis** quotes a cited memory only while it is still the confirmed revision the plan was
  bound to and readable under the question's own rules. A memory that was edited, replaced or
  deleted, or whose subject became sensitive, is named by its reference and not quoted. A plan
  that cited nothing says that the request is its only reason.
- **Result** is what the log recorded: the created or completed output, a failed attempt whose
  writes were rolled back, a run blocked by a changed permission or source, a cancellation, or
  a reversal. A recommendation says that it has no effects and cannot be approved or run.
- **Undo** prints `agent-me action rollback` for a completed action and `action cancel` for one
  that has not run. It never performs them: "Can you undo that?" is answered with how.
- A plan labelled `sensitive` is counted, never described, without the per-question opt-in.
  Every action begins as an owner request, so the answer states that rule instead of inferring
  a motive: the twin has no reason of its own to report.

## Limits

- Routing is a finite English and Chinese pattern set that must cover the whole question. It is
  not a semantic classifier. "When did I change jobs?" stays a timeline question, "Where do I come
  from?" stays a question about the owner, and "Can I delete the staging database?" is not about
  a record. A phrasing outside the set falls back to ordinary recall; choose `intent` to be exact.
- An action question must be about the twin: "What did I do in 2025?" stays a timeline question.
  "Why did you write that?" may be about an answer, so "write", "make", "add", "plan", "run" and
  "finish" route to actions only when the question names a task, note, plan or action.
  "Can I cancel my subscription?" is not about an action. A title is matched by its words, not
  its meaning, and time words or `since`/`until` do not narrow the list: each action carries its
  dates. One answer describes at most five actions and counts the rest; `agent-me action list`
  shows every plan.
- The action log is what the store recorded. Erasing an action record under
  [owner control](OWNER_CONTROL.md) removes it from these answers, and imported plans stay in
  their inert archive and are not listed.
- Pending and deleted records are never described. Deleting a record
  purges its snapshots, so its history cannot be reported afterwards. A sensitive record, earlier
  value or source name appears only with the per-question sensitive opt-in.
- History is what the store recorded. Revision history from before the revision table existed
  cannot be reconstructed, and timestamps are when the store was changed, not when a fact became
  true; use valid time for that ([identity and time](IDENTITY_TIME.md)).
- A `known` status means the quoted values match current confirmed records. It does not mean the
  records are true.
- Private chat answers these questions locally even when provider delivery is checked, and stores
  the exchange in the transcript like any other turn. Clear the transcript separately. Outside
  these questions, chat also names a disputed, inferred or outdated record when it is all that
  matches ([chat memory](CHAT_MEMORY.md#recall-precision--检索准确性)).
- Private chat keeps its own read scope: a record that names no subject is the owner's, whatever
  its key. `ask` assumes that only for conventional owner fields and otherwise lists the record
  under `unlinked` ([personal retrieval](PERSONAL_RETRIEVAL.md)). The selected project does not
  narrow these answers; name the record you mean.

## Evaluation

```bash
make evaluate-accountability
```

Expected: `ACCOUNTABILITY_EVAL 28/28 passed`. One fictional workspace is taken through a
replacement, a learned record, a disputed and an inferred belief, a sensitive record, a pending
candidate and a deletion, then through an executed action that cites a learned record, a
recommendation and a sensitive plan. The cases ask the six questions in English and Chinese, check
that sensitive, pending and deleted values never appear, that questions which only resemble these
keep their ordinary route, and that asking to forget or to undo changes nothing. Tests make the
suite fail when routing is removed, when a sensitive record or action leaks, or when an action is
reported without its basis.

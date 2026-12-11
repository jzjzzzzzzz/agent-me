# Accountability questions / 可问责的回答

The [roadmap](../ROADMAP.md#what-success-looks-like) sets one long-term test: an owner can ask
what the twin knows, where that came from, when it changed, what it is uncertain about, why it
answered as it did, and whether a record can be corrected or deleted, and receive clear,
inspectable answers. The private workspace answers all six from confirmed records. No model is
called, nothing is written, and the same privacy rules apply as for any other question.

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
| Can I correct or delete it? / 我可以更正或删除它吗？ | `control` | The exact review commands for each record and what deletion does not remove |

Name what you mean to narrow an answer: "Where does my current project come from?",
"When did my role change?", "How sure are you about my birthplace?", "Why did you say I live in
Berlin?", "How do I correct my name?". A question that only points back ("that", "it") is
answered for the owner's whole profile, because `ask` keeps no conversation and private chat
does not replay its transcript.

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

## Limits

- Routing is a finite English and Chinese pattern set that must cover the whole question. It is
  not a semantic classifier. "When did I change jobs?" stays a timeline question, "Where do I come
  from?" stays a question about the owner, and "Can I delete the staging database?" is not about
  a record. A phrasing outside the set falls back to ordinary recall; choose `intent` to be exact.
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

Expected: `ACCOUNTABILITY_EVAL 18/18 passed`. One fictional workspace is taken through a
replacement, a learned record, a disputed and an inferred belief, a sensitive record, a pending
candidate and a deletion. The cases ask the six questions in English and Chinese, check that
sensitive, pending and deleted values never appear, that questions which only resemble these keep
their ordinary route, and that asking to forget changes nothing. Tests make the suite fail when
routing is removed or when a sensitive record leaks.

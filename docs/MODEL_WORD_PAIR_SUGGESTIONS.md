# Proposal: model-suggested word pairs

**Status: proposal, not implemented.** Nothing described here exists yet. It needs the owner's
approval before any code sends data to a provider.

## Problem

Personal retrieval is lexical. A question in one language about a record written in another
finds nothing until the owner pairs the words ([term equivalents](PERSONAL_RETRIEVAL.md#owner-defined-term-equivalents)).
The roadmap's ledger lists this as open: reworded and cross-language questions need either
owner-defined equivalents, which now exist, or a model-assisted rewrite, which does not.

## Proposal

A model suggests word pairs. The owner approves them. Retrieval uses only approved pairs.

1. A question returns `unknown`.
2. If the owner has enabled suggestions and opts in for this request, the question text alone
   goes to the configured provider. The provider is asked for words in the other workspace
   language that mean the same as the question's content words, for example `move` → `搬`.
3. The suggestions come back as **pending word pairs**. They are shown to the owner and are not
   used by retrieval.
4. The owner accepts, edits or discards each one. An accepted pair becomes an ordinary term
   equivalent: revisioned, exported, and cleared by a purge.
5. The owner asks again, and retrieval runs locally, as it does today.

## Why this shape

- **No answer rests on unreviewed model output.** A model can propose a wrong or over-broad
  pair, such as `New York` → `York`. Because a pair is only a candidate until the owner accepts
  it, a bad suggestion can't make an unsupported question answered by itself. This is the same
  rule as [model-assisted literal learning](SEMANTIC_LEARNING.md): candidates stay pending
  until reviewed.
- **Memory never leaves the machine.** Only the question is sent. Records, keys, entity names
  and documents are not, so the provider can't learn what the workspace contains from the
  request. The question itself is private and may name people or places. That is why both
  consents below are required.
- **The fix is durable and inspectable.** An accepted pair helps every later question, can be
  read and removed in the workbench, CLI or API, and is covered by the existing tests for
  pairs (whole words, in order, no symbols).

## Consent and disclosure

- A new disclosure namespace, `question`, disabled by default. The existing
  [disclosure policy](DISCLOSURE.md) must enable it and name the reviewed provider target.
- Every request needs explicit opt-in, like `allow_provider: true` on private chat.
- An audit event records that a suggestion request was authorized, and how many pairs came
  back. It never records the question or the terms.
- The provider request ignores ambient proxy settings, as the existing adapter does.
- The response is untrusted data. Each suggested term must pass the same validation as a
  term the owner types (2–8 terms, at most 60 characters, letters, numbers, spaces, `-` and
  `'` only). Anything else is dropped, and the drop is counted.

## Alternatives considered

- **Rewrite the question with a model and retrieve with the rewrite directly.** Rejected: an
  unreviewed rewrite could match an unrelated record, so an unsupported question could be
  answered, which the benchmark forbids.
- **Send record vocabulary to the provider so it can map the question onto it.** Rejected: it
  discloses memory content that the question alone does not.
- **A bundled bilingual dictionary.** Possible later, with no provider involved. It is large,
  only as good as its coverage, and still needs the owner's review to avoid over-broad pairs.

## How it would be measured

- Provider calls in tests use a mock transport, as the disclosure tests already do. The tests
  check the exact request body: the question is present, and no record text, key or entity
  name appears.
- An adversarial mock returns over-broad and malformed pairs. Suggestions alone must leave
  every unsupported benchmark question unanswered (0/42), and malformed terms must be dropped.
- Accepting the mock's correct pairs for the three cross-language questions must answer them,
  exactly as the fixture's owner pairs do today.

## Open questions for the owner

- Should suggestions run only when the owner asks for them, or be offered automatically after
  an `unknown` answer? Asking each time is the conservative default.
- Should the provider see the whole question, or only the words left after the question's
  framing words are removed? The second sends less, but gives the model less context.

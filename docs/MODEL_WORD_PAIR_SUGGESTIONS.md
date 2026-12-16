# Model-suggested word pairs

Personal retrieval is lexical. A question in one language about a record written in another
finds nothing until the owner pairs the words
([term equivalents](PERSONAL_RETRIEVAL.md#owner-defined-term-equivalents)). This optional step
lets a model propose those pairs. It is off by default, and it never answers a question
by itself.

## How it works

1. The owner asks for the content words of a question. "When did I move to Berlin?" gives
   `move` and `Berlin`. This is local and sends nothing.
2. The owner reviews the words, removes or changes any they do not want to send, and names the
   language their records are written in, such as `zh`.
3. With every consent below, those words, the language code and fixed instructions go to the
   configured provider. Nothing else does.
4. The provider's suggestions, such as `move = 搬`, are stored as **pending**. Retrieval, chat
   recall and the export do not read pending suggestions.
5. The owner accepts, corrects or discards each one. An accepted pair becomes an ordinary term
   equivalent: revisioned, exported, and cleared by a purge.
6. The owner asks the question again, and retrieval runs locally as before.

## What is sent, and what is not

The outbound request holds two messages: the fixed instructions in `suggestion.py`, and
`{"language": "zh", "terms": ["move", "Berlin"]}`. The rest of the question, records, keys,
entity names, documents, chat history and the owner ID are never included. Each word must
pass the checks a typed term does (letters, numbers, spaces, `-` and `'`, at most 60
characters), and a request carries at most 12 words.

The words can still be private: a name or a place is content. That is why the owner sees
them first, and why each request needs consent.

## Consent

All of these must hold, or nothing is sent:

- The [disclosure policy](DISCLOSURE.md) is enabled, names the configured provider target,
  lists the `question` namespace and allows the `private` label. Allowing chat disclosure
  does not allow this: `question` is its own switch, absent from the default policy.
- The request repeats the reviewed target ID and the disclosure revision. If either changed,
  the request is refused.
- The request sets `allow_provider: true` (CLI: `--allow-provider`).
- Fewer than 50 suggestions are waiting for review.

If the policy or the pending suggestions change while the provider is answering, the reply is
not kept. The words had already been sent by then; revoking stops later requests.

The audit log records that a request was authorized or denied, how many words, suggestions
and dropped items there were, and when a reply was refused. It never records a word.

## The reply is untrusted

The reply must be exactly `{"pairs": [{"term": ..., "equivalents": [...]}]}`; anything else
is refused whole and nothing is stored. Inside it, each item stands alone. An item is dropped
and counted when it:

- names a word that was not sent, or repeats one;
- has no equivalents, more than three, or one that is not text;
- has a term the owner could not have typed, such as `C++` or a sentence of instructions;
- has an invisible character, such as a variation selector, that would make a pair look like
  another one or like nothing;
- has other fields.

A suggestion the owner already has, as a pair or as a pending suggestion, is counted as known
and not stored twice. A suggestion can still be wrong or too broad. That is the owner's call
at review, and it is why a pending suggestion changes nothing.

## API

All routes are under `/api/v1/personal/retrieval/equivalents/suggestions` and need the
bearer token.

| Request | What it does |
| --- | --- |
| `GET` | Pending suggestions and their revision, with `configured`, `target_id`, `disclosure_revision`, `permitted`, `max_terms` and `max_pending`. Sends nothing. |
| `POST /terms` with `{question}` | Returns `{terms}`, the question's content words. Sends nothing. |
| `POST` with `{terms, language, expected_revision, expected_disclosure_revision, reviewed_target_id, allow_provider}` | Sends the words and stores the suggestions as pending. Returns the pending list with `suggested`, `known` and `dropped` counts. 403 without consent, 409 when a revision changed. |
| `POST /review` with `{expected_revision, expected_equivalents_revision, accept: [{id, terms?}], discard: [id]}` | Accepts or discards pending suggestions. `terms` replaces a suggestion's words with the owner's correction. Returns `{suggestions, equivalents}`. |

## Web workbench

**Review word pairs** has a **Suggested word pairs** section. Type a question and choose
**Show the words**, which sends nothing. Edit the list, name the language of your records, tick
**Send these words to the model provider** and choose **Ask for suggestions**. The tick covers
exactly the words, language, provider target and disclosure policy on screen when you gave it:
changing any of them clears it, and so does every send, whether it succeeds or fails. Each
waiting suggestion can be corrected and accepted, or discarded. Accepting is disabled while
the word pair box above has unsaved text, because accepting reloads that box. While
suggestions are not permitted, the section says so and the send controls are disabled.

## CLI

The CLI reads the provider from an explicit private file, never from the environment, as
`semantic ingest` does.

```bash
cli() { PYTHONPATH=backend .venv/bin/python -m app.agent_cli --data-dir /tmp/agent-me-demo "$@"; }
cli equivalents terms --question "When did I move to Berlin?"
cli equivalents suggestions --provider-config provider.json   # target ID, revisions, permitted
cli equivalents suggest --terms-json '["move", "Berlin"]' --language zh \
  --provider-config provider.json --expected-revision 1 --expected-disclosure-revision 2 \
  --reviewed-target-id <target_id> --allow-provider
cli equivalents review --review-json \
  '{"expected_revision": 2, "expected_equivalents_revision": 1, "accept": [{"id": "<id>"}]}'
```

## Storage and versions

- Pending suggestions live in the workspace, are **not exported**, and are cleared by a
  purge. A destination with suggestions waiting for review does not count as empty for
  import.
- The `question` namespace is a new value in the stored disclosure policy, which an older
  application cannot read. The database schema and the export are therefore version 10. An
  import still accepts versions 6 to 9, and refuses an older snapshot that claims the namespace.
  As with every import, the destination's disclosure policy stays off.

## How it is measured

`backend/tests/test_term_suggestions.py` checks, against a mock provider:

- the exact outbound body, and that no record text, key, question framing or owner ID is in it;
- that each missing consent sends nothing;
- that a hostile reply is dropped item by item, and a malformed one refused whole;
- on the [personal question benchmark](PERSONAL_RETRIEVAL.md#evaluation), with the owner's
  pairs replaced by suggestions: pending suggestions, including over-broad ones such as
  `Paris = 柏林`, leave 0 of 42 unsupported questions answered and the three cross-language
  questions unanswered. Accepting the correct ones and discarding the rest answers 11 of 11
  reworded questions and still 0 of 42 unsupported ones.

## Limits

- The suggestions are only as good as the model, and the benchmark uses a mock, so it says
  nothing about any real model's quality.
- A reply wrapped in a code fence or prose is refused; the provider must return bare JSON.
- Rejected designs: retrieving directly with a model's rewrite of the question, which could
  answer unsupported questions; and sending record vocabulary to the provider, which would
  disclose what the workspace contains.

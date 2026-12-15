# Personal retrieval and grounded answers

The pure Agent core now provides local `ask`, `retrieve`, and `verify` operations. They share typed
contracts and run without an HTTP server, model provider, `.env`, or frontend. Remaining roadmap
work is tracked in the [acceptance ledger](AGENT_IMPLEMENTATION.md).

## How an answer is formed

1. Route the **owner's question**, never source instructions, to recall/profile/preferences/projects/
   timeline/relationships. Callers can specify the intent instead of relying on bounded heuristics.
   "Who am I" asks for the profile only where no word follows it in its clause, so "Who am I?" and
   "OK, who am I?" answer with the owner's profile, while "Who am I mentoring?" is a recall question.
   "When did", "When was", "What happened" and "timeline" or "history" ask for the timeline.
   Questions about the records themselves, such as "Where did that come from?" or "What are you
   uncertain about?", and about the twin's own actions, such as "Why did you act this way?",
   take one of six [accountability](ACCOUNTABILITY.md) routes instead.
2. Resolve an explicit ID/alias or a detected confirmed entity mention. Ambiguous aliases require
   clarification, not a guessed merge. Owner identity binding is explicit.
3. Combine lexical matches, controlled field synonyms, aliases, current reviewed relationships,
   temporal selection and optional public/private Markdown. This hybrid does not require a vector
   service or graph backend; it is not a general embedding-semantic or unrestricted NLP guarantee.
   Lexical matches drop the same question-framing words as private chat recall, fold regular
   English inflections and read a list of irregular forms ("ran", "gave", "written") as the word
   they inflect. A record that covers only part of the question counts only exact words
   ([measured](CHAT_MEMORY.md#word-forms-in-private-memory)). A word that only names a kind of
   record, such as "decide", is met by a record of that kind, so "What did I decide about
   storage?" finds a decision about storage that never says "decide".
   In a Chinese question, question words (什么, 哪里, 谁, 怎么, 多少, 什么时候 and others) and
   filler characters (我, 的, 是) are set aside, so 我的家乡在哪里 finds 家乡在杭州 and "Sam 是谁"
   lists what is recorded about Sam. Each remaining character must then be in the record: one
   missing character is another word, so 我喜欢喝什么酒 does not find 喜欢喝乌龙茶. A Chinese
   question still does not find an English record.
4. Apply subject, current/historical privacy, temporal and optional confidence limits before assembly.
5. Detect differing accepted values of common semantic field aliases such as `identity.name` and
   `profile.name`. They become disputed, not two confident biographical assertions. This is a bounded
   field-consistency check, not general natural-language contradiction detection.
6. Assemble whole evidence records within count/character budgets. A presentation preference cannot
   evict the only primary answer. Preferences alone never establish an unsupported factual answer.
   A preference is the answer only to a question that asks for it: one that says "prefer",
   "preference", "favorite", "I like/love/enjoy" (喜欢, 偏好) and whose other words the preference
   covers ("What editor do I prefer?", "Do I like Vim?"), "What do I prefer?", which lists them,
   or a question about the response style. "Is Vim the best editor?" and "What is Vim like?" are
   not answered by a preference, and the owner's preference does not answer for someone else.
7. Draft typed atomic values and re-read current authority before verification/composition.

Every result includes evidence IDs/paths/revisions, belief, effective sensitivity, declared confidence,
observation/episode/validity time, deterministic match reasons, context size, and public stage outcomes.
Traces contain counts/outcomes, not private reasoning. A `known` result means exact source-backed values,
not proof of real-world truth or semantic entailment of an arbitrary paraphrase.

## Atomic claims and live verification

Claims have a constrained kind, subject, field, literal value, belief, declared confidence and one evidence
ID. Supported kinds are memory values, declared episode times, document quotations, owner-curated entity
labels, and reviewed relationship triples. A compound source paragraph remains a quotation; the system
does not pretend it has verified every implied proposition inside it.

`ClaimVerifier` recomputes eligible authoritative retrieval for the original request. It does not trust
caller-supplied excerpts or a claimed verified status. Changed/deleted/sensitive/newly unreviewed evidence,
changed values/subjects/fields/confidence, and out-of-budget records invalidate a claim. Uncertain beliefs
stay `uncertain`; style/context-only records cannot verify factual assertions.

The composer emits only literal verified/uncertain values with paths, never unconstrained generated
personal facts. Rejected stale claims and their old text are omitted from the answer object, including
when deletion occurs between retrieval and verification. Subsequent mutations after verification are
not a global cancellation mechanism; returned evidence describes its verified observation point.

No model provider is called by this new grounded-local path, even when the legacy service is configured
with `LLM_*`. The existing `/personal/chat` remains the separate reference generated/extractive-chat
contract; it does not acquire these stronger atomic guarantees. This separation preserves compatibility
and does not falsely label arbitrary existing provider prose as verified.

## Owner scope and uncertainty

Use `entity owner ID` or `/identity/owner` to bind a confirmed person as the local owner's identity.
The workspace owner UUID remains the ownership identifier; the bound entity is a separately curated
subject. Entity labels are identifiers, not certified legal names.

A field word such as "name", "job", "skills", "goals" or "project" reads the owner's field only
when the field is the asker's own. Between "my" (or 我) and the field word only a qualifier may
stand ("my current role", "my full name", 我现在的职业), and the field word may not be followed by
"of" and something else. "What is my dog's name?", "What is my sister's job?", "What is the name
of my bank?" and 我的宠物叫什么名字 therefore stay `unknown` instead of being answered with the
owner's name or job. The list of qualifiers is finite; an unlisted adjective ("my legal name")
falls back to the lexical rule and may go unanswered.

Profile/self questions include bound owner memory and conventional unbound owner fields, not a friend's
entire profile. Explicit subject questions do not borrow another person's matching field. Public fictional
repository examples and untimed/unbound Markdown cannot establish the owner's identity. Unknown or
hidden subjects remain unknown; sensitive aliases/records require owner opt-in.

A confirmed record that names no subject and uses another key, such as `employer`, is not assumed to
describe the owner. When such a record matches a question about the owner, the answer stays
`unknown` and says so: `unlinked` lists the keys that were left out, without their values, and the
text explains how to link them. Link the record to the owner's identity, or store it under a
conventional owner field (`identity.`, `profile.`, `goals.`, `projects.`, `decisions.`, `events.`).

Answer states are `known`, `partial`, `unknown`, `disputed`, `inferred`, `outdated`, and `ambiguous`.
Expired evidence can explain lack of a current answer, but an old version of a field becomes context-only
when an eligible current value already answers it. This prevents expired project information from
polluting a current-project assertion. Confidence is not fabricated: a minimum-confidence filter excludes
null/insufficient scores, including derived relationship evidence whose supporting memory lacks a score.

## Time and relationships

`as_of` is a declared-validity point; `known_at` is an observation cutoff. `since`/`until` form a half-open
validity/episode window. Explicit controls override natural time recognition. The bounded local router
recognizes English `in/during/year YYYY`, Chinese `YYYY年`, `last year`/`去年`, and `yesterday`/`昨天` using UTC
calendar windows. Multiple different implicit years require explicit bounds; complex expressions should
use the typed controls instead of relying on a guess.

The words that select a period are not also required of a record. "Where did I work in 2023?" looks
for "work" among the records valid in 2023, and a question that names only a period, such as "What did
I do in 2025?" or "What happened last year?", lists that period's events and decisions.

Declared `occurred_at`, not learning time, answers "when" questions. A "when" question names its
episode: with the framing words and any period set aside, an event or decision is used only when it
covers the rest of the question by the lexical rule in step 3. "When did I launch the beta?" is
answered with the date of the beta launch and the record's text. "When did I buy a bicycle?" is
`unknown` when no such episode is recorded; it is never answered with the dates of other episodes.
An undated episode may be returned as context, and the answer then says that the matching record has
no declared date; it cannot fabricate one. When a dated episode answers, an undated record on the same
words is context. A timeline question that names nothing, such as "What is my timeline?", "Show my
full history" or "What happened?", lists every episode in scope, newest first, each with its date.

The match is lexical. A reworded question ("When did I complete the demo?" for "Finished the demo")
or a question in another language than the record finds nothing; ask with the record's words or
its key, pass `since`/`until`, or pair the words as described next.

### Owner-defined term equivalents

The owner can say which words mean the same, such as "move" and 搬, or "launch" and 上线.
A record that contains one term of a group is then also matched by the group's other terms, in
personal retrieval and in private chat recall. With "move"–搬 and "Berlin"–柏林 recorded, "When did I
move to Berlin?" finds the event 搬到了柏林. A term with Chinese characters is present when
the record contains it as written; another term is present when its words appear in the record
together and in order, inflections folded as in the question ("launch" is in "Launches on
2027-03-01"; "New York" is not in "a new park in York").

Only the paired words change. A group adds words to a record; it never removes a word from the
question, so "When did I move to Paris?" still needs Paris and stays `unknown`, and 下线 is not
上线. Nothing is inferred or sent to a provider: without a group the match stays lexical.

`GET /api/v1/personal/retrieval/equivalents` returns `{revision, policy: {groups}}`.
`POST` with `{expected_revision, policy: {groups: [{terms: [...]}, ...]}}` replaces the groups and
answers 409 when the revision changed. A group has 2 to 8 distinct terms of at most 60
characters; there are at most 200 groups. Terms are NFKC-normalized and trimmed, and may contain
only letters, numbers, spaces, hyphens and apostrophes: "C++" would otherwise be matched as "C".
A term made only of framing words, such as "in", matches nothing. The audit
log records the number of groups, never the terms. Groups are exported (since snapshot version 9),
imported into an empty workspace, and cleared by a workspace purge.

A model can propose pairs for the owner to review. This is off by default, sends only words the
owner reviewed, and keeps every suggestion pending until the owner accepts it. See
[model-suggested word pairs](MODEL_WORD_PAIR_SUGGESTIONS.md).

In the web workbench, **Review word pairs** shows the groups one per line, words separated by
`=` (`move = 搬`), and saves them with the revision it loaded. A line the server would refuse is
flagged before anything is sent.

The local CLI does the same without an HTTP server:

```bash
PYTHONPATH=backend .venv/bin/python -m app.agent_cli --data-dir /tmp/agent-me-demo equivalents list
PYTHONPATH=backend .venv/bin/python -m app.agent_cli --data-dir /tmp/agent-me-demo \
  equivalents configure --expected-revision 1 --policy-json '{"groups": [{"terms": ["move", "搬"]}]}'
```

A fact that declares its validity shows it in the answer: `identity.city: Lives in Berlin (valid
from 2023-05-01)`, or `(valid 2019-01-01 to 2023-05-01)` for one that ended. "Since when", "until
when" and "how long" are framing, so "Since when do I live in Berlin?" and "How long have I lived
in Berlin?" find that record and its date. The answer states the declared dates; it does not
compute a duration, and a record without declared validity shows none.

"When did I start at Fictional Harbor?" and "When did I join …?" are answered the same way: a
fact that covers the rest of the question and declares when it began is the answer, with its
start date. The question is about the owner, so the employer is read as a word of the owner's
record even when it is also a known organization, unless the request names another subject. A
dated episode answers only when it says "start" itself, and a fact with no declared start is not
offered as an answer to "when". When several dated facts fit, such as a role before and after a
promotion, none of their start dates is known to be the one asked for, and the start reading
answers nothing. The exception is a question that names only the field ("When did I start my
current job?"): it means the field's current value, so the one current record answers. In the same way "how long have I …" and "since when" need a declared start,
and "until when" needs a declared end; "How long is my commute?" asks for a length and is an
ordinary question.

Distinct episodes/windows are not mistaken for a
contradiction merely because they share a key. Untimed Markdown and current-only entity labels/relationship
triples are excluded from historical/window claims; dated ingested memories can supply historical evidence.

A question reaches a relationship of its subject in three ways. A relationship question ("Who
works on Orchid?", "What is my relationship with Maya?") lists the subject's relationships. A
project question ("What are my projects?", "What am I working on?") lists those with a project
at one end, so an employer, a mentor or a friend is not listed as a project. Any other question
states a relationship when all its words are the relationship's own: its predicate, the names of
its other end, or the kind of its other end. "Who mentors me?" and "Who is my mentor?" meet
`mentors`, "Who are my friends?" meets `friend_of`, "Do I work?" meets `works_at` and
`works_on`, and "What projects do I have?" meets every relationship to a project. When such a
question says "with" ("Who do I work with?"), the relationships of others to the same target with
the same predicate are stated too, so the answer shows who shares the project. "Where do I work?" asks for a
place, so an organization answers before a project that meets the same word, and the project is
stated only when no organization is. Each line states its direction;
which end a question asks for is not guessed, because "Who did I meet?" is true of a
relationship stored either way, so "Who do I mentor?" also shows who mentors the subject. A Chinese kind word (项目, 公司) is
met as a whole word, never by one of its characters. Each line is a reviewed relationship; no new
one is derived. Predicates are English identifiers, so a Chinese
question reaches them only through a routed phrase (谁参与, 关系, 我的项目).

Current relationships are owner-reviewed edges with fresh confirmed memory evidence and confirmed
endpoints. Their triples are not inferred from nearby lexical matches. A changed/deleted supporting
revision removes the relationship from answer context. Relationship predicates are still owner assertions;
source linking alone does not prove their semantic truth.

## Documents and privacy

Native callers may supply public/private `KnowledgeBase` objects. The CLI uses the workspace's
`knowledge/` directory as private Markdown and only adds public documents when the owner explicitly
passes `--public-knowledge`. The authenticated API uses its existing configured public/private roots.
Paths are namespaced (`public/knowledge`, `private/knowledge`, `memory`, `identity`, `relationship`).

KnowledgeBase's existing symlink/file/corpus limits remain enforced. No arbitrary URL or path is fetched
from a question. Private Markdown remains manually maintained knowledge, not automatically classified
PII; structured sensitivity labels do not magically classify those files. The local path sends no context
outside the deployment. Source instructions remain quoted data and never grant tool authority.

## Local CLI

From the repository root:

```bash
PYTHONPATH=backend .venv/bin/python -m app.agent_cli --help
```

New operations (IDs come from the existing identity/memory list operations):

| Command | Purpose |
| --- | --- |
| `entity owner` / `entity owner ID` / `entity owner --clear` | Inspect, bind or clear the owner's confirmed person subject |
| `ask QUESTION` | JSON grounded answer, literal claims, live verification and trace |
| `retrieve QUESTION` | Inspect hybrid evidence selection without composing an answer |
| `verify FILE` | Revalidate bounded JSON VerifyRequest against live authority |

`ask`/`retrieve` support intent (including the six [accountability](ACCOUNTABILITY.md) intents), subject ID/alias, `as_of`, `known_at`, `since`, `until`, sensitive opt-in,
minimum confidence, record/context budgets, locale, document opt-out, and an explicit public knowledge root.
Use `--help` on the operation for exact flags. Verification files are limited to 256 KiB. Unknown answers
are valid successful queries, not CLI errors. No ask operation silently persists a new belief or action.

## API

All paths have prefix `/api/v1/personal`, require the existing owner token, and use `Cache-Control: no-store`.

| Method | Route | Contract |
| --- | --- | --- |
| POST | `/ask` | AskRequest → PersonalAnswer |
| POST | `/retrieve` | AskRequest → RetrievalResult |
| POST | `/verify` | `{request: AskRequest, claims: AtomicClaim[]}` → VerifiedClaim[] |
| GET / POST | `/identity/owner` | Inspect / set `{entity_id: ID or null}` |

AskRequest controls are strictly typed; question/context are also bounded by server configuration.
Verification results distinguish exact source matches, uncertain beliefs, absent current context,
altered claims and non-factual presentation/context evidence. The optional owner-subject binding is
included in version-8 private export, not in public profile or public Q&A.

## Evaluation

```bash
make evaluate-retrieval
```

Expected: `RETRIEVAL_EVAL 20/20 passed`. Cases include bilingual/synonym support beyond lexical overlap,
profile and preference fidelity, unsupported questions, temporal/current projects, absent learning history,
known/unknown episode time, a "when" question that names one of several episodes, one that names an
unrecorded episode, period-only and period-qualified questions, sensitive opt-in, relationship
retrieval/deletion, ambiguity, semantic-field conflicts and injection-as-data. Tests additionally cover
namespace collisions, budgets, forged claims,
live deletion, confidence filters, owner scoping, API/CLI behavior and absence of provider calls.
The suite contains positive and negative cases; disabling field support, or letting a "when" question
list every episode again, is tested to make it fail.

`make evaluate-personal-questions` measures answers in the roadmap's five question categories. It
asks the Agent [118 labeled questions](../course/fixtures/personal_question_cases.json), in English
and Chinese, about one fictional workspace with people, projects, an organization, preferences,
dated episodes and facts with declared validity. A case names the records and relationships the
answer must state, any it may also state, the answer state, and text it must contain, such as a
date. One unrelated record in the answer fails the case. A question is `direct` (it uses the
record's words, a field word or a routed phrase), `unsupported` (nothing answers it, so the answer
must be `unknown`) or `reworded` (only meaning connects it to the record). Reworded questions are
reported, not required, but answering one with other evidence fails.

| Category | Direct answered | Unsupported answered | Reworded answered (reported) |
| --- | ---: | ---: | ---: |
| factual | 18/18 | 0/13 | 2/2 |
| temporal | 11/11 | 0/10 | 3/3 |
| preference | 15/15 | 0/8 | 2/2 |
| project | 10/10 | 0/6 | 2/2 |
| relationship | 11/11 | 0/5 | 2/2 |
| all | 65/65 | 0/42 | 11/11 |

The first measurement, over 93 questions, answered 31 of the 61 direct ones and 6 of the 21
unsupported ones. Fifteen questions from two independent reviews of these changes were added
later; each had been answered wrongly, or lost, at some point in the work;
the script's history records each cause as it was fixed. The gate passes when every case has its
recorded outcome: a miss is listed in the script with its cause, and the gate fails when a listed
miss starts to pass or an unlisted case fails. What remains:

- Three of the eleven reworded questions ask in one language about a record written in the
  other: 我喜欢用什么编辑器 for "Prefers Vim for editing", "When did I move to Berlin?" for
  搬到了柏林, and Orchid 什么时候上线 for "Launches on 2027-03-01". They are answered
  because the fixture's owner paired five words (move–搬, Berlin–柏林, launch–上线,
  editor–编辑器, prefer–喜欢用); without those [term equivalents](#owner-defined-term-equivalents)
  they find nothing. Three unsupported questions check that a pairing does not answer more
  than it says: "When did I move to Paris?", Orchid 什么时候下线 and 我讨厌用什么编辑器.
  A model can [suggest pairs](MODEL_WORD_PAIR_SUGGESTIONS.md) for the owner to review, but a
  suggestion answers nothing until the owner accepts it. A model-assisted rewrite, which would
  need no pairing, does not exist.
- The other eight rest on short word lists and idioms, not on understanding. "How do
  I take my coffee?" is read as asking how it is liked, and "Is Cedar still active?" as asking
  for the recorded status, which is shown as written ("Paused since autumn") and not turned into
  yes or no. "For a living" and
  the Chinese words 住在 and 状态 name the role, city and status fields, whose keys are English.
  朋友, 导师, 同事, "colleagues" and "coworkers" stand for the predicates `friend_of`, `mentors`
  and the people who share a `works_*` target. A word outside these lists is still unmatched.

`.venv/bin/python scripts/evaluate_personal_questions.py --markdown` prints the table and the
listed cases.

`make evaluate-private-matching` asks personal retrieval and private chat recall the same 43 labeled
questions about inflected and reworded owner records, against the exact-word rule each used before.
See [word forms in private memory](CHAT_MEMORY.md#word-forms-in-private-memory).

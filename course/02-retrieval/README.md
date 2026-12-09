# Lesson 02 — Build and Test the Retrieval Pipeline

[Previous: Grounded Q&A](../01-grounded-qa/README.md) · [Course home](../README.md) · [简体中文](../translations/zh-CN/02-retrieval/README.md) · [Next: Role design](../03-role-design/README.md)

**Time:** 60–75 minutes · **Level:** Beginner–Intermediate · **Produces:** a retrieval regression test

## Why this lesson matters

Most grounded-system failures are decided before a writer role runs. If document loading drops a
heading, chunking separates a key qualifier, tokenization mishandles a language, or ranking favors
a generic paragraph, downstream roles receive the wrong evidence.

A retriever should be treated as a testable subsystem with explicit inputs, outputs, limits, and
quality measures—not as a mysterious database call.

## Learning objectives

By the end, you can:

- trace loading → chunking → tokenization → scoring → ranking;
- calculate the reference implementation's overlap score by hand;
- explain deterministic tie-breaking;
- distinguish retrieval precision from recall;
- explain, with measured results, why inflection folding needed a precision guard;
- add a focused regression test for multiple documents;
- identify where a production retriever would need stronger controls.

## The current algorithm

Agent-Me uses a deliberately small lexical retriever:

1. recursively find Markdown files under `KNOWLEDGE_DIR`;
2. reject symlinks, paths outside the root, invalid UTF-8, oversized files, or an oversized corpus;
3. turn each nonempty Markdown block into a candidate chunk;
4. retain ATX heading text while stripping heading markers, and record the headings of the
   sections that contain each chunk;
5. apply Unicode NFKC normalization and case folding, then tokenize Unicode words and individual
   Han characters;
6. drop question-framing words such as `how`, `does`, `can`, `tell` and the possessive `s`
   (`QUESTION_STOP_WORDS`, the list private chat recall and personal retrieval also use);
7. fold regular English inflections, so `plans`, `planned` and `planning` all become `plan`;
8. compute overlap between the remaining unique question terms and the terms of the chunk and its
   section headings;
9. score `|query ∩ chunk| / |query|` and reject scores below `0.75` by default;
10. keep a partial match only when it shares at least two *distinctive* terms with the question
    (explained below);
11. sort by descending score, then path and excerpt for stable ties;
12. return at most four matches by default.

For question term set \(Q\) and paragraph term set \(P\) (the chunk and its section headings)
after steps 5–7:

```text
score(Q, P) = |Q ∩ P| / max(|Q|, 1)
```

This resembles query coverage. Apart from the guard in step 10, it does not consider how rare a
term is, and it never considers term frequency, semantic similarity, word order, negation, or
whether the paragraph actually answers the question. The threshold is a conservative abstention
guard, not proof of entailment.

`LITERAL_MATCHING` keeps the original algorithm (exact tokens, a shorter stop-word list, no guard
and no heading context) so evaluations can compare against it:
`search(question, matching=LITERAL_MATCHING)`.

## Why use a simple baseline?

A deterministic lexical retriever is useful for teaching because:

- every score can be explained;
- no embedding service or vector database is required;
- tests are fast and stable;
- regressions in loading and chunking are visible;
- later improvements can be compared against a known baseline.

Its simplicity is not a claim of state-of-the-art quality.

## Inflections and the distinctive-support guard

The first baseline compared exact tokens, so a visitor asking "How does the example agent plan
projects?" got no answer: the profile says "project planning". Step 7 fixes this with the
inflectional steps of the [Snowball English stemmer](https://snowballstem.org/algorithms/english/stemmer.html):
plural and third-person `-s`, `-ed`, `-ing`, final `-y` and final `-e`. `fold_inflection`
implements them in plain Python and was checked word for word against the official Snowball code
on more than two million words. The derivational steps are left out, because suffixes such as
`-ity` or `-able` change meaning more often: `accessible` and `accessibility` stay different terms.

Folding alone was not safe. In a profile about "the example agent", the words `example` and `agent`
appear in nearly every paragraph. "Does the example agent write poetry?" then scores 3/4 on any
paragraph saying the agent *writes* something, although nothing mentions poetry. The original
matcher rejected that question only because `write` and `writes` differed, and folding removes
that lucky accident.

Step 10 handles the case directly instead of relying on the accident. A term is *common* when it
appears in more than half of the paragraphs, and in at least two. Past half, the
Robertson–Spärck Jones weight used by BM25 turns negative: such a term counts against relevance,
not for it. A complete match is always kept. A partial match is kept only when at least two of
the shared terms are not common, so one shared verb is never enough.

### Section headings as context

A heading followed by a blank line forms a block of its own. That block has no body, so it never
becomes a chunk, and its words used to be invisible to search: "What is the example agent's morning
routine?" found nothing, because `routine` appears only in the heading `# Weekly routine`.

Each chunk now records the headings of the sections that contain it: the nearest heading at each
level above it, until a heading of the same or a higher level starts another section. The default
policy adds their terms to the chunk's terms when it scores, so the routine paragraph covers all
four question terms. The excerpt is still the paragraph alone, so source revisits still find
earlier excerpts in the joined paragraph text. Comment lines inside fenced code are never headings.

Only the default reads headings, because a heading lends the same words to every paragraph of its
section. In [`knowledge/example-profile.md`](../../knowledge/example-profile.md), the title
`# Example profile` reaches all three paragraphs. There "Is poetry in the example agent profile?"
covers three of four terms on both paragraphs about the agent. The guard rejects it, because
`example`, `agent` and `profile` are common. `LITERAL_MATCHING` has no guard, and it stays the
unchanged baseline.

### Measured comparison

[`scripts/evaluate_public_retrieval.py`](../../scripts/evaluate_public_retrieval.py) asks 39
human-labeled questions of a fictional corpus in
[`course/fixtures/public_retrieval_corpus`](../fixtures/public_retrieval_corpus/). The labels
in [`public_retrieval_cases.json`](../fixtures/public_retrieval_cases.json) were written before
any matcher was measured, and each records the sentence that justifies it. An answerable question
passes when its top source is relevant, because the extractive writer answers from that source;
an unsupported question passes when nothing is returned.

| Policy | literal | inflection | paraphrase | multilingual | Answered | Unsupported grounded |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| literal matching (before) | 6/6 | 3/14 | 0/5 | 1/1 | 10/26 | 1/13 |
| folding, no guard | 6/6 | 14/14 | 2/5 | 1/1 | 23/26 | 8/13 |
| guard, no folding | 6/6 | 3/14 | 0/5 | 1/1 | 10/26 | 0/13 |
| folding and guard, no headings | 6/6 | 12/14 | 0/5 | 1/1 | 19/26 | 0/13 |
| default (after) | 6/6 | 13/14 | 0/5 | 1/1 | 20/26 | 0/13 |

Each part fails alone. Folding without the guard grounds 8 of 13 unsupported questions, and the
guard without folding answers nothing new. Together they answer 19 questions instead of 10, lose
none, and ground no unsupported question. That includes "Has the example agent visited Mars?",
which the original matcher grounded because the profile says the agent "has visited
lighthouses". Section headings then answer the routine question as well: 20 questions, still with
none lost and no unsupported question grounded.

Private chat recall and personal retrieval reuse steps 5–7 for owner memory records, but not the
guard. Among the 11 fictional records in
[`private_matching_cases.json`](../fixtures/private_matching_cases.json), only `profile` is common,
so "Do I plan two-week holidays?" would keep three distinctive terms shared with "Plans projects
in two-week cycles". Instead, a record that covers only part of the question counts only the words
they share exactly. [`scripts/evaluate_private_matching.py`](../../scripts/evaluate_private_matching.py)
measures both paths; see [word forms in private memory](../../docs/CHAT_MEMORY.md#word-forms-in-private-memory).

### Known limits

- **Light verbs.** "Where does the example agent go hiking?" fails because `go` appears in no
  paragraph or heading, so the question shares only one distinctive term, `hike`. The evaluator
  lists it as a known miss and fails if it starts to pass, so the list stays accurate.
- **Broad headings.** A heading's words count for every paragraph in its section, whatever the
  paragraph says. "What is the example agent's weekly routine for poetry?" matches both routine
  paragraphs through `weekly` and `routine`, although nothing mentions poetry. A paragraph that
  contained "weekly routine" itself would match the same way; headings spread those words further.
- **Setext headings.** Only ATX headings (`# Title`) label sections. A title underlined with `===`
  or `---` stays part of its block's text and gives no context to the paragraphs below it.
- **Paraphrase.** `like` and `enjoy`, `hobbies` and `hikes`, irregular forms (`wrote`,
  `written`) and derivations (`accessibility`) do not match. They need synonyms or semantic
  retrieval; the evaluator reports them but does not gate them.
- **Collisions.** Folding merges a few different words, such as `locale` and `local`, `meaning`
  and `mean`, or `settings` and `set`.
- **Rarely used names.** Only words used in more than half the paragraphs count as common. A name
  used in a few paragraphs still counts as distinctive, so the guard cannot discount it.
- **Tiny corpora.** In a one-paragraph corpus no term can be common, so the guard only requires
  two shared terms.

On a 15 MB corpus of 250 documents, close to the 16 MB limit, folding raised the median search
time from about 0.8 s to about 1.0 s. `fold_inflection` caches up to 2¹⁸ words, about 34 MiB when
full: search reads every paragraph in the same order, and a cache smaller than the corpus
vocabulary would miss on nearly every lookup. Heading context added about 0.04 s on a corpus of
that size with a heading every few paragraphs; each search folds a section's headings once. No
dependency was added, and no text leaves the process.

## Runtime I/O and cache boundary

The API reuses immutable parsed `Document` values only while a filesystem signature is unchanged.
It still scans metadata and repeats the root, symlink, file-type, per-file size, document-count, and
aggregate-byte checks on every access; adding, editing, or removing a Markdown file invalidates the
cached corpus. API routes run the synchronous scan/search in a worker thread so it does not block
FastAPI's async event loop.

This is a process-local performance cache, not storage or a source of truth. A restart begins with
an empty cache, and the configured filesystem remains authoritative.

## Read the implementation

Open [`backend/app/text.py`](../../backend/app/text.py) and then
[`backend/app/knowledge.py`](../../backend/app/knowledge.py). Follow:

1. `normalized_tokens`, `QUESTION_STOP_WORDS`, and `fold_inflection`;
2. `TermMatching`, `LITERAL_MATCHING`, `INFLECTION_MATCHING`, and `_has_distinctive_support`;
3. `_ATX_HEADING`, `_Chunk`, `_content_chunks`, and `_chunk_terms`;
4. `KnowledgeBase.documents`;
5. `KnowledgeBase.search`;
6. `Match`, `Document`, and `KnowledgeLoadError`.

Then read [`backend/tests/test_knowledge.py`](../../backend/tests/test_knowledge.py) and
[`backend/tests/test_text.py`](../../backend/tests/test_text.py). Connect each security or behavior
branch to at least one test.

## Hands-on lab

### Step 1 — run focused tests

```bash
.venv/bin/pytest -q backend/tests/test_knowledge.py
```

### Step 2 — calculate a score

Given:

```text
Question: How does the agent plan a project?
Chunk: For project planning, the example agent starts with user goals.
```

Use a short Python probe to compare the original and current terms:

```bash
.venv/bin/python - <<'PY'
from app.knowledge import INFLECTION_MATCHING, LITERAL_MATCHING
q = "How does the agent plan a project?"
p = "For project planning, the example agent starts with user goals."
for name, matching in (("literal", LITERAL_MATCHING), ("inflection", INFLECTION_MATCHING)):
    query, chunk = matching.terms(q), matching.terms(p)
    print(name, "query:", sorted(query), "overlap:", sorted(query & chunk))
    print(name, "score:", len(query & chunk) / len(query))
PY
```

The literal policy scores 2/3 because `plan` and `planning` differ; the default folds both to
`plan` and scores 1.0. Folded terms are comparison keys, not words to display: `studies` becomes
`studi`. Collaboration metrics use `match_terms` from `text.py`, which folds the same way but keeps
stop words. Both start from NFKC plus case folding, so composed `résumé` and decomposed
`re\u0301sume\u0301` produce the same term.

### Step 3 — inspect ranked matches

```bash
.venv/bin/python - <<'PY'
from app.knowledge import KnowledgeBase
kb = KnowledgeBase("knowledge")
for rank, match in enumerate(kb.search("How does the example agent plan a project?"), 1):
    print(rank, match.score, match.document.path)
    print(match.excerpt, "\n")
PY
```

Change one noun at a time. Observe when results disappear and when a generic token creates an
unexpected result.

### Step 4 — inspect chunk boundaries

Add a temporary file to your branch:

```markdown
# Retrieval Notes

## Constraint
The service must remain offline in local mode.

## Different topic
The garden needs water every morning.
```

Search for `offline constraint`. Confirm the heading and sentence stay in the same normalized
chunk. Delete the temporary file after the experiment unless it is part of your exercise.

### Step 5 — add a regression test

Add a test using `tmp_path` to create two Markdown documents and verify:

- the better-covered document ranks first;
- both returned paths are repository-relative POSIX paths;
- ties are stable;
- `limit=1` returns one match;
- an unrelated question returns no match.

Run:

```bash
.venv/bin/pytest -q backend/tests/test_knowledge.py
```

### Step 6 — run the labeled evaluation

```bash
make evaluate-public-retrieval
.venv/bin/python scripts/evaluate_public_retrieval.py --markdown
```

The first command prints every case with its literal and current outcome; the second prints the
comparison table above, including both ablations. Then try a mutation on a scratch branch: make
`_has_distinctive_support` return `True`, rerun, and note which unsupported questions become
grounded. Revert the change afterwards.

## Retrieval quality: precision and recall

Suppose a case has three truly relevant chunks.

- **Recall@4:** how many of those relevant chunks appear in the first four results?
- **Precision@4:** how many of the first four results are relevant?

High recall with low precision burdens the critic with noise. High precision with low recall may
omit a qualifier needed for a complete answer. The best tradeoff depends on corpus size, question
type, latency, and downstream context limits.

For this course, relevance labels are human-authored in fixtures. The public retrieval fixture
also records each label's basis: the sentence that answers the question, or a statement of what no
document says. A reviewer can check a label without running code. A production evaluation should
also record who labeled the data, ambiguity, corpus version, and language.

## Security boundaries in loading

The loader rejects several unsafe or unreliable cases:

- symbolic links that could escape the intended knowledge root;
- resolved paths outside that root;
- files above `MAX_DOCUMENT_BYTES`;
- more than `MAX_KNOWLEDGE_DOCUMENTS` Markdown files;
- a combined Markdown size above `MAX_KNOWLEDGE_BYTES`;
- unreadable or invalid UTF-8 content;
- a configured path that is not a directory.

The first size limit is per file; the latter two bound the whole discovered snapshot. Count and
aggregate-byte failures are determined from metadata before any document body is parsed. The loader
fails the entire snapshot instead of silently skipping files, and readiness, chat, collaboration,
and cache refreshes all use the same limits.

These controls address filesystem trust. They do not make the Markdown factually trustworthy.
Corpus review and authorization are separate responsibilities.

## Exercises

### Required — multilingual retrieval case

Add one small English/CJK Markdown fixture inside a test temporary directory. Verify both languages
produce deterministic matches. Describe the important limitation of treating each CJK character as
a token.

### Intermediate — tune the minimum score

Call `search(..., min_score=...)` with values `0`, a boundary equal to a result score, and a
threshold above all results. Add a hard-negative fixture that shares vocabulary with the corpus.
Explain how the threshold changes precision, recall, and abstention without proving entailment.
With the default policy the distinctive-support guard still removes weak partial matches at
`min_score=0`; pass `matching=LITERAL_MATCHING` to see raw coverage scores.

### Advanced — compare a second ranking method

Implement a test-only BM25 or semantic-ranking experiment. Do not replace the baseline without:

- versioned relevance labels;
- measured comparison;
- dependency and privacy analysis;
- latency and failure-mode documentation.

The inflection-aware default went through these four steps; use
[`scripts/evaluate_public_retrieval.py`](../../scripts/evaluate_public_retrieval.py) as the
template for your comparison.

### Advanced — fix a known miss

Make "Where does the example agent go hiking?" find `outdoors.md`. `go` is a light verb here:
`hiking` carries the meaning, and no paragraph says `go`. Adding `go` to the stop words is the quick
fix, but "Does the example agent write Go?" would then lose `go` and fully match every paragraph in
which the agent writes something. Prefer a narrower rule, such as ignoring `go` only before an
`-ing` word; `normalized_tokens` returns a set, so a rule about word order needs `token_spans`.
Remove `inflection-hiking` from `KNOWN_MISSES`, rerun the evaluation, and show that no unsupported
question became grounded and no answer was lost.

## Check your understanding

1. Why does a deterministic tie-break matter in tests and incident analysis?
2. What information is lost by using sets of tokens?
3. Can a high overlap score prove entailment? Why not?
4. Which loader controls protect the filesystem, and which protect answer quality?
5. If recall improves but grounded false positives rise, what should you inspect next?
6. Why did folding inflections ground more unsupported questions until the guard was added?
7. Why do section headings count only when scoring, and only in the default policy?

## Completion checklist

- [ ] I can calculate the overlap score by hand.
- [ ] I traced loading, chunking, tokenization, ranking, and limiting.
- [ ] I ran focused retrieval tests.
- [ ] I added a multi-document or multilingual regression case.
- [ ] I can explain precision versus recall for this system.
- [ ] I can name at least three limitations of the lexical baseline.
- [ ] I ran the labeled public retrieval evaluation and can explain each known miss.

## Further reading

- [Python `pathlib`](https://docs.python.org/3/library/pathlib.html)
- [scikit-learn text feature extraction](https://scikit-learn.org/stable/modules/feature_extraction.html#text-feature-extraction)
- [Information retrieval evaluation overview](https://nlp.stanford.edu/IR-book/html/htmledition/evaluation-of-ranked-retrieval-results-1.html)
- [Snowball English (Porter2) stemmer](https://snowballstem.org/algorithms/english/stemmer.html)
- [Stemming and lemmatization](https://nlp.stanford.edu/IR-book/html/htmledition/stemming-and-lemmatization-1.html)
- [Okapi BM25 and term weighting](https://nlp.stanford.edu/IR-book/html/htmledition/okapi-bm25-a-non-binary-model-1.html)

---

**Previous: [Lesson 01](../01-grounded-qa/README.md)** · **Next: [Lesson 03 — Design collaborating roles](../03-role-design/README.md)**

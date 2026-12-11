from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Callable, Iterator
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from itertools import groupby
from pathlib import Path
from threading import RLock

from .text import (
    HAN_FILLERS,
    IRREGULAR_FORMS,
    QUESTION_STOP_WORDS,
    fold_inflection,
    normalized_tokens,
    token_spans,
    without_han_question_words,
)

_ATX_HEADING = re.compile(r"^\s{0,3}(?P<marks>#{1,6})\s+(?P<text>.+?)(?:\s+#+)?$")
_MIN_QUERY_COVERAGE = 0.75
_STOP_WORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "do",
        "does",
        "for",
        "from",
        "how",
        "i",
        "in",
        "is",
        "it",
        "of",
        "on",
        "or",
        "that",
        "the",
        "this",
        "to",
        "was",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "with",
        "you",
        "your",
    }
)


class KnowledgeLoadError(RuntimeError):
    """Raised when the configured knowledge corpus cannot be loaded safely."""

    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class Document:
    title: str
    path: str
    text: str


@dataclass(frozen=True)
class Match:
    document: Document
    excerpt: str
    score: float


@dataclass(frozen=True)
class _KnowledgeFile:
    resolved: Path
    relative_path: str
    size: int
    modified_ns: int
    changed_ns: int


@dataclass(frozen=True)
class TermMatching:
    """How a question's words are compared with a paragraph's or a record's words.

    ``LITERAL_MATCHING`` is the original reference behavior: exact normalized
    terms and a short stop-word list. ``INFLECTION_MATCHING``, the default, folds
    regular English inflections ("plans", "planned", "planning" -> "plan"), drops
    the question-framing words chat recall also ignores, requires distinctive
    support for partial matches, and counts the headings of the sections around a
    paragraph among its terms. course/02-retrieval explains and measures both.
    ``RECORD_MATCHING`` gives owner memory records the same terms in private chat
    recall and personal retrieval, where a partial match must use exact words and
    listed irregular forms count as the word they inflect.
    scripts/evaluate_private_matching.py measures it.

    Markdown search reads ``distinctive_support`` and ``heading_context``; owner
    records read ``exact_partial_matches``. Every path reads the terms.
    """

    fold_inflections: bool
    stop_words: frozenset[str]
    distinctive_support: bool
    heading_context: bool
    # Owner records: a match that covers only part of the question must do so with the
    # question's exact words, so folding can complete a match but never makes a partial
    # one. "Do I plan two-week holidays?" then misses "Plans projects in two-week cycles".
    exact_partial_matches: bool = False
    # Owner records: a word that only names a record's kind, such as "decide" for a
    # decision, is met by a record of that kind. See ``KIND_WORDS``.
    kind_words: bool = False
    # Owner records: a listed irregular form counts as the word it inflects, so "run"
    # meets "Ran a half marathon". See ``IRREGULAR_FORMS``.
    irregular_forms: bool = False
    # Owner records: Chinese question words (什么, 哪里, 谁) and filler characters (我, 的,
    # 是) frame a question and are not required of a record.
    han_question_words: bool = False

    def exact_terms(self, value: str) -> set[str]:
        """Return the terms of a question, paragraph or record without folding."""
        return normalized_tokens(value) - self.stop_words

    def terms(self, value: str) -> set[str]:
        """Return the comparable terms of a question, paragraph or record."""
        if not self.fold_inflections:
            return self.exact_terms(value)
        terms: set[str] = set()
        for token in normalized_tokens(value):
            if token in self.stop_words:
                continue
            if self.irregular_forms:
                token = IRREGULAR_FORMS.get(token, token)
            term = fold_inflection(token)
            if term not in self.stop_words:  # "doing" -> "do" is still a framing word
                terms.add(term)
        return terms


LITERAL_MATCHING = TermMatching(
    fold_inflections=False,
    stop_words=_STOP_WORDS,
    distinctive_support=False,
    heading_context=False,
)
# Heading context needs the distinctive-support guard: a heading lends the same words
# to every paragraph in its section, and the guard discounts words most paragraphs share.
INFLECTION_MATCHING = TermMatching(
    fold_inflections=True,
    stop_words=QUESTION_STOP_WORDS,
    distinctive_support=True,
    heading_context=True,
)
# A record is one short key and value, so it has no section headings. The distinctive
# support guard would not stop a partial match on another topic either: among a few
# records almost no word is common. Partial matches use exact words instead.
RECORD_MATCHING = TermMatching(
    fold_inflections=True,
    stop_words=QUESTION_STOP_WORDS,
    distinctive_support=False,
    heading_context=False,
    exact_partial_matches=True,
    kind_words=True,
    irregular_forms=True,
    han_question_words=True,
)


# Words that ask for a kind of record instead of describing its content. "What did I decide
# about storage?" asks for a decision about storage, and a decision rarely says "decide".
KIND_WORDS = {
    "decision": (
        "decide decides decided deciding decision decisions "
        "choose chooses chose chosen choosing choice choices"
    ),
    "preference": (
        "prefer prefers preferred preference preferences favorite favorites favourite favourites"
    ),
    "event": "event events happen happens happened",
}


# "Do I like Vim?" asks for a preference; "What is Berlin like?" does not. These words name
# the preference kind only after a first-person subject.
_LIKING_WORDS = "like love enjoy take"
# The terms of a question that names nothing a record could contain.
_NO_TOPIC = frozenset({"\x00"})
_HAN_FUNCTION = frozenset(
    "在有人好会要对不和一上下大小是的也都就还很个这那能可来说看想把被让给与或但而"
)
# "How do I take my coffee?" asks how it is liked, as "I like" does.
_LIKING = re.compile(
    r"(?<!\w)(?:i|we)\s+(?:(?:\w+\s+)?(?:like|love|enjoy)|take\s+(?:my|our))(?!\w)"
)


def record_kind(kind: str, key: str) -> str:
    """A record's kind, or the kind its conventional key prefix names."""
    head = key.casefold().split(".", 1)[0].removesuffix("s")
    return head if kind == "fact" and head in KIND_WORDS else kind


@dataclass(frozen=True)
class RecordQuery:
    """A question's terms for scoring owner memory records, as asked and folded."""

    exact: frozenset[str]
    folded: frozenset[str]
    # The question says "I like", "I love" or "I enjoy", which asks for a preference.
    liking: bool = False

    @classmethod
    def of(cls, question: str, matching: TermMatching) -> RecordQuery:
        liking = bool(_LIKING.search(unicodedata.normalize("NFKC", question).casefold()))
        if matching.han_question_words:
            question = without_han_question_words(question)
        query = cls(
            frozenset(matching.exact_terms(question)),
            frozenset(matching.terms(question)),
            liking,
        )
        if not matching.han_question_words:
            return query
        query = query.minus(HAN_FILLERS)
        if len(query.folded) == 1 and query.folded <= _HAN_FUNCTION:
            # 在, 有 or 人 left alone of 我在吗 is part of many words and names no topic;
            # 车 left of 我的车 does.
            # The question still asked for something, so it keeps a term no record has
            # rather than becoming an empty question, which lists what is known.
            return cls(_NO_TOPIC, _NO_TOPIC, liking)
        return query

    def minus(self, terms: AbstractSet[str]) -> RecordQuery:
        """Drop the same terms from both forms, such as filler characters."""
        return RecordQuery(self.exact - terms, self.folded - terms, self.liking)

    def without(self, value: str, matching: TermMatching) -> RecordQuery:
        """Drop the terms of an alias or field word, compared in the same form."""
        return RecordQuery(
            self.exact - matching.exact_terms(value),
            self.folded - matching.terms(value),
            self.liking,
        )

    def for_kind(self, kind: str, matching: TermMatching) -> RecordQuery:
        """The question as put to one kind of record: words that only name that kind are met."""
        words = KIND_WORDS.get(kind) if matching.kind_words else None
        if words and kind == "preference" and self.liking:
            words += " " + _LIKING_WORDS
        return self.without(words, matching) if words else self

    def names(self, kind: str, matching: TermMatching) -> bool:
        """Whether the question uses a word for this kind: "prefer", or "like" after "I"."""
        return self.for_kind(kind, matching).folded != self.folded

    def asks_only_for(self, kind: str, matching: TermMatching) -> bool:
        """Whether nothing is left once the kind is named: "What did I decide?"."""
        return bool(self.folded) and not self.for_kind(kind, matching).folded

    def overlap(self, record: str, matching: TermMatching) -> tuple[float, frozenset[str]]:
        """Return the share of the question a record covers, and the terms they share."""
        folded = self.folded & matching.terms(record)
        if self.folded and folded == self.folded:
            return 1.0, folded
        if matching.exact_partial_matches:
            exact = self.exact & matching.exact_terms(record)
            if matching.han_question_words and any(
                len(term) == 1 and "\u3400" <= term <= "\u9fff" for term in self.exact - exact
            ):
                # Each Chinese character is a term, so one that is missing is another
                # word: 喜欢喝什么酒 does not ask about 喜欢喝乌龙茶.
                return 0.0, exact
            return len(exact) / max(len(self.exact), 1), exact
        return len(folded) / max(len(self.folded), 1), folded


def _has_distinctive_support(overlap: set[str], query: set[str], common: set[str]) -> bool:
    """Accept a partial match only when two shared terms are not common to the corpus.

    Words such as the subject's name can appear in most paragraphs. Without this
    check, "Does the example agent write poetry?" would score 3/4 on any paragraph
    saying the example agent "writes" anything, although none mentions poetry.
    """
    return overlap == query or len(overlap - common) >= 2


def _excerpt(
    paragraph: str,
    query: set[str],
    limit: int = 1_000,
    *,
    anchor: tuple[int, int] | None = None,
    terms: Callable[[str], set[str]] = normalized_tokens,
) -> str:
    """Bound text around an exact locator, when supplied, or the matching terms."""
    if len(paragraph) <= limit:
        return paragraph

    # Match the same word/Han token boundaries and normalization as search. Keep
    # original-text offsets so excerpts remain readable and preserve Unicode.
    hits = (
        [anchor]
        if anchor is not None
        else [
            (start, end)
            for start, end in token_spans(paragraph)
            if terms(paragraph[start:end]) & query
        ]
    )
    if not hits:
        return paragraph[:limit]

    first, last = hits[0][0], hits[-1][1]
    all_hits_fit = last - first <= limit
    if all_hits_fit:
        start = max(0, min(first - (limit - (last - first)) // 2, len(paragraph) - limit))
    else:
        start = max(0, min(first - limit // 2, len(paragraph) - limit))
    end = start + limit
    # Avoid cutting a word at either edge when a small adjustment is possible.
    if start and paragraph[start].isalnum():
        boundary = next(
            (index for index in range(start, min(end, start + 100)) if paragraph[index].isspace()),
            -1,
        )
        if boundary >= 0 and boundary + 1 <= first:
            start = boundary + 1
            end = start + limit
    if end < len(paragraph) and paragraph[end - 1].isalnum():
        boundary = next(
            (
                index
                for index in range(end - 1, max(start, end - 100) - 1, -1)
                if paragraph[index].isspace()
            ),
            -1,
        )
        if boundary >= (last if all_hits_fit else hits[0][1]):
            end = boundary
    return paragraph[start:end]


_H1_HEADING = re.compile(r"^ {0,3}#[ \t]+(.*)$")
_CODE_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


def _fenced_lines(text: str) -> Iterator[tuple[str, bool]]:
    """Mark fenced code and its delimiters, including across blank lines."""
    fence_marker = ""
    for line in text.splitlines():
        fence = _CODE_FENCE.match(line)
        if fence_marker:
            # A closing fence must match the opening type and be at least as long.
            if (
                fence
                and fence.group(1)[0] == fence_marker[0]
                and len(fence.group(1)) >= len(fence_marker)
                and not fence.group(2).strip(" \t")
            ):
                fence_marker = ""
            yield line, True
        elif fence and (fence.group(1)[0] == "~" or "`" not in fence.group(2)):
            fence_marker = fence.group(1)
            yield line, True
        else:
            yield line, False


def _title(path: Path, text: str) -> str:
    for line, fenced in _fenced_lines(text):
        if fenced:
            continue
        match = _H1_HEADING.match(line)
        if match:
            title = re.sub(r"(?:^|[ \t]+)#+[ \t]*$", "", match.group(1)).strip()
            if title:
                return title
    return path.stem.replace("-", " ").replace("_", " ").title()


@dataclass(frozen=True)
class _Chunk:
    """A searchable Markdown block and the headings of the sections that contain it.

    ``text`` is what search returns as an excerpt and what source revisits locate.
    ``headings`` runs from the outermost section to the nearest one. It is scoring
    context only and never becomes part of ``text``.
    """

    text: str
    headings: tuple[str, ...]


def _content_chunks(text: str) -> list[_Chunk]:
    """Split Markdown at blank lines into chunks that remember their section headings.

    A heading followed by a blank line forms a block with no body, which is not a
    chunk. It still labels every chunk below it until a heading of the same or a
    higher level starts another section. Headings inside fenced code are text.
    """
    chunks: list[_Chunk] = []
    sections: list[tuple[int, str]] = []  # (level, text) of each open section
    for has_text, block in groupby(_fenced_lines(text), key=lambda item: bool(item[0].strip())):
        if not has_text:
            continue
        lines: list[str] = []
        headings: tuple[str, ...] | None = None  # the open sections at the first body line
        for raw_line, fenced in block:
            heading = None if fenced else _ATX_HEADING.fullmatch(raw_line)
            if heading:
                level, title = len(heading.group("marks")), heading.group("text").strip()
                while sections and sections[-1][0] >= level:
                    sections.pop()
                sections.append((level, title))
                lines.append(title)
            else:
                if headings is None:
                    headings = tuple(title for _, title in sections if title)
                lines.append(raw_line.strip())
        normalized = "\n".join(line for line in lines if line).strip()
        if headings is not None and normalized:  # a block of headings alone has no body
            chunks.append(_Chunk(normalized, headings))
    return chunks


def _chunk_terms(
    chunk: _Chunk, matching: TermMatching, heading_terms: dict[tuple[str, ...], set[str]]
) -> set[str]:
    """Return a chunk's terms and, when the policy reads headings, its sections' terms.

    Every chunk of a section shares its headings, so ``heading_terms`` keeps their
    terms for the rest of one search instead of folding them again for each chunk.
    """
    terms = matching.terms(chunk.text)
    if matching.heading_context and chunk.headings:
        if chunk.headings not in heading_terms:
            heading_terms[chunk.headings] = matching.terms("\n".join(chunk.headings))
        terms |= heading_terms[chunk.headings]
    return terms


class KnowledgeBase:
    def __init__(
        self,
        directory: str,
        *,
        max_document_bytes: int = 1_000_000,
        max_documents: int = 256,
        max_corpus_bytes: int = 16_000_000,
    ) -> None:
        if max_document_bytes < 1:
            raise ValueError("max_document_bytes must be positive")
        if max_documents < 1:
            raise ValueError("max_documents must be positive")
        if max_corpus_bytes < 1:
            raise ValueError("max_corpus_bytes must be positive")
        self.directory = Path(directory)
        self.max_document_bytes = max_document_bytes
        self.max_documents = max_documents
        self.max_corpus_bytes = max_corpus_bytes
        self._cache_lock = RLock()
        self._cached_root: Path | None = None
        self._cached_signature: tuple[tuple[str, int, int, int], ...] | None = None
        self._cached_documents: tuple[Document, ...] = ()

    def _files(self, root: Path) -> list[_KnowledgeFile]:
        result: list[_KnowledgeFile] = []
        total_bytes = 0
        try:
            paths = self.directory.rglob("*.md")
            for path in paths:
                if path.is_symlink():
                    raise KnowledgeLoadError("knowledge_symlink_rejected")
                try:
                    resolved = path.resolve(strict=True)
                    relative_path = resolved.relative_to(root).as_posix()
                except (OSError, ValueError) as error:
                    raise KnowledgeLoadError("knowledge_path_rejected") from error
                if not resolved.is_file():
                    continue
                try:
                    stat = resolved.stat()
                    if stat.st_size > self.max_document_bytes:
                        raise KnowledgeLoadError("knowledge_document_too_large")
                except KnowledgeLoadError:
                    raise
                except OSError as error:
                    raise KnowledgeLoadError("knowledge_document_unreadable") from error

                if len(result) >= self.max_documents:
                    raise KnowledgeLoadError("knowledge_document_count_exceeded")
                total_bytes += stat.st_size
                if total_bytes > self.max_corpus_bytes:
                    raise KnowledgeLoadError("knowledge_corpus_too_large")

                result.append(
                    _KnowledgeFile(
                        resolved=resolved,
                        relative_path=relative_path,
                        size=stat.st_size,
                        modified_ns=stat.st_mtime_ns,
                        changed_ns=stat.st_ctime_ns,
                    )
                )
        except OSError as error:
            raise KnowledgeLoadError("knowledge_directory_unavailable") from error
        return sorted(result, key=lambda item: item.relative_path)

    @staticmethod
    def _signature(
        files: list[_KnowledgeFile],
    ) -> tuple[tuple[str, int, int, int], ...]:
        return tuple(
            (item.relative_path, item.size, item.modified_ns, item.changed_ns) for item in files
        )

    def _read(self, files: list[_KnowledgeFile]) -> list[Document]:
        result: list[Document] = []
        total_bytes = 0
        for item in files:
            try:
                remaining_corpus_bytes = self.max_corpus_bytes - total_bytes
                read_limit = min(self.max_document_bytes, remaining_corpus_bytes)
                with item.resolved.open("rb") as source:
                    raw = source.read(read_limit + 1)
                if len(raw) > self.max_document_bytes:
                    raise KnowledgeLoadError("knowledge_document_too_large")
                total_bytes += len(raw)
                if total_bytes > self.max_corpus_bytes:
                    raise KnowledgeLoadError("knowledge_corpus_too_large")
                text = raw.decode("utf-8")
            except KnowledgeLoadError:
                raise
            except (OSError, UnicodeError) as error:
                raise KnowledgeLoadError("knowledge_document_unreadable") from error

            result.append(
                Document(
                    title=_title(Path(item.relative_path), text),
                    path=item.relative_path,
                    text=text,
                )
            )
        return result

    def documents(self) -> list[Document]:
        if not self.directory.exists():
            with self._cache_lock:
                self._cached_root = None
                self._cached_signature = None
                self._cached_documents = ()
            return []

        try:
            root = self.directory.resolve(strict=True)
        except OSError as error:
            raise KnowledgeLoadError("knowledge_directory_unavailable") from error
        if not root.is_dir():
            raise KnowledgeLoadError("knowledge_directory_invalid")

        files = self._files(root)
        signature = self._signature(files)
        with self._cache_lock:
            for _ in range(2):
                if root == self._cached_root and signature == self._cached_signature:
                    return list(self._cached_documents)

                documents = self._read(files)
                refreshed_files = self._files(root)
                refreshed_signature = self._signature(refreshed_files)
                if signature == refreshed_signature:
                    self._cached_root = root
                    self._cached_signature = signature
                    self._cached_documents = tuple(documents)
                    return list(self._cached_documents)
                files = refreshed_files
                signature = refreshed_signature

        raise KnowledgeLoadError("knowledge_corpus_changed")

    def search(
        self,
        question: str,
        *,
        limit: int = 4,
        min_score: float = _MIN_QUERY_COVERAGE,
        matching: TermMatching = INFLECTION_MATCHING,
    ) -> list[Match]:
        """Rank paragraphs by the share of the question's terms they contain.

        With ``matching.heading_context``, a paragraph also contains the terms of its
        section headings. The excerpt is still the paragraph alone.
        """
        if not 0 <= min_score <= 1:
            raise ValueError("min_score must be between 0 and 1")
        query = matching.terms(question)
        if not query:
            return []
        candidates: list[tuple[Document, str, set[str], float]] = []
        # How many paragraphs contain each query term; counted in the same pass.
        paragraph_frequency: Counter[str] = Counter()
        paragraphs = 0
        heading_terms: dict[tuple[str, ...], set[str]] = {}
        for document in self.documents():
            for chunk in _content_chunks(document.text):
                paragraphs += 1
                overlap = query & _chunk_terms(chunk, matching, heading_terms)
                paragraph_frequency.update(overlap)
                score = len(overlap) / len(query)
                if score >= min_score:
                    candidates.append((document, chunk.text, overlap, score))
        # A term is common when more than half the paragraphs, and at least two, use it.
        common = {
            term
            for term, count in paragraph_frequency.items()
            if count >= 2 and count * 2 > paragraphs
        }
        matches = [
            Match(
                document=document,
                excerpt=_excerpt(paragraph, overlap, terms=matching.terms),
                score=round(score, 4),
            )
            for document, paragraph, overlap, score in candidates
            if not matching.distinctive_support or _has_distinctive_support(overlap, query, common)
        ]
        matches.sort(key=lambda item: (-item.score, item.document.path, item.excerpt))
        return matches[:limit]

    def revisit_sources(
        self,
        references: list[tuple[str, str]],
        question: str,
        *,
        matching: TermMatching = INFLECTION_MATCHING,
    ) -> list[Match]:
        """Locate prior excerpts in current public documents; never read a client path directly."""
        documents = {document.path: document for document in self.documents()}
        query = matching.terms(question)
        matches: list[Match] = []
        seen: set[tuple[str, str]] = set()
        for path, previous_excerpt in references:
            previous_excerpt = previous_excerpt.strip()
            reference = path, previous_excerpt
            if reference in seen or path not in documents:
                continue
            seen.add(reference)
            document = documents[path]
            chunks = _content_chunks(document.text)
            if not chunks:
                continue
            # Locators index paragraph text alone; section headings never enter it.
            paragraphs = [chunk.text for chunk in chunks]
            text = "\n\n".join(paragraphs)
            position = text.find(previous_excerpt) if previous_excerpt else -1
            anchor = None
            if position >= 0:
                end = position + len(previous_excerpt)
                offsets, offset = [], 0
                for paragraph in paragraphs:
                    offsets.append((offset, offset + len(paragraph)))
                    offset += len(paragraph) + 2
                covered = [
                    i for i, (start, stop) in enumerate(offsets) if start < end and stop > position
                ]
                if len(covered) > 1:
                    # A previously expanded window still exists: keep its location stable.
                    window = text[position:end]
                else:
                    index = covered[0]
                    first_index = max(0, index - 1)
                    window = "\n\n".join(paragraphs[first_index : index + 2])
                    # Incidental query hits in a long neighbor must not evict the
                    # exact passage that identified this source in the first place.
                    window_start = offsets[first_index][0]
                    anchor = position - window_start, end - window_start
            else:
                # An edited source (or an unrecognized locator) must use current server text.
                heading_terms: dict[tuple[str, ...], set[str]] = {}
                index = max(
                    range(len(chunks)),
                    key=lambda i: len(query & _chunk_terms(chunks[i], matching, heading_terms)),
                )
                window = "\n\n".join(paragraphs[max(0, index - 1) : index + 2])
            excerpt = _excerpt(window, query, limit=3000, anchor=anchor, terms=matching.terms)
            if any(m.document.path == path and m.excerpt == excerpt for m in matches):
                continue
            score = len(query & matching.terms(excerpt)) / len(query) if query else 0.0
            matches.append(Match(document=document, excerpt=excerpt, score=round(score, 4)))
        return matches

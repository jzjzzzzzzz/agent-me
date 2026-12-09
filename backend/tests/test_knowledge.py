from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest

from app.knowledge import (
    INFLECTION_MATCHING,
    LITERAL_MATCHING,
    RECORD_MATCHING,
    KnowledgeBase,
    KnowledgeLoadError,
    RecordQuery,
    _content_chunks,
    _excerpt,
    _has_distinctive_support,
)
from app.text import normalized_tokens


def test_documents_are_relative_sorted_and_utf8(tmp_path: Path) -> None:
    nested = tmp_path / "nested"
    nested.mkdir()
    (nested / "b.md").write_text("# Beta\n\nSecond", encoding="utf-8")
    (tmp_path / "a.md").write_text("# Alpha\n\n你好", encoding="utf-8")

    documents = KnowledgeBase(str(tmp_path)).documents()

    assert [item.path for item in documents] == ["a.md", "nested/b.md"]
    assert [item.title for item in documents] == ["Alpha", "Beta"]
    assert documents[0].text.endswith("你好")


def test_oversized_document_is_rejected_without_exposing_its_path(tmp_path: Path) -> None:
    (tmp_path / "private-name.md").write_text("0123456789", encoding="utf-8")

    with pytest.raises(KnowledgeLoadError) as captured:
        KnowledgeBase(str(tmp_path), max_document_bytes=5).documents()

    assert captured.value.code == "knowledge_document_too_large"
    assert "private-name" not in str(captured.value)


def test_document_count_limit_is_inclusive_and_counts_nested_files(tmp_path: Path) -> None:
    nested = tmp_path / "nested"
    nested.mkdir()
    (tmp_path / "a.md").write_text("a", encoding="utf-8")
    (nested / "b.md").write_text("b", encoding="utf-8")

    documents = KnowledgeBase(str(tmp_path), max_documents=2).documents()

    assert [document.path for document in documents] == ["a.md", "nested/b.md"]
    with pytest.raises(KnowledgeLoadError) as captured:
        KnowledgeBase(str(tmp_path), max_documents=1).documents()
    assert captured.value.code == "knowledge_document_count_exceeded"
    assert str(tmp_path) not in str(captured.value)


def test_aggregate_byte_limit_is_inclusive_and_rejects_one_byte_over(tmp_path: Path) -> None:
    nested = tmp_path / "nested"
    nested.mkdir()
    (tmp_path / "a.md").write_text("1234", encoding="utf-8")
    (nested / "b.md").write_text("56789", encoding="utf-8")

    documents = KnowledgeBase(str(tmp_path), max_corpus_bytes=9).documents()

    assert [document.path for document in documents] == ["a.md", "nested/b.md"]
    with pytest.raises(KnowledgeLoadError) as captured:
        KnowledgeBase(str(tmp_path), max_corpus_bytes=8).documents()
    assert captured.value.code == "knowledge_corpus_too_large"
    assert str(tmp_path) not in str(captured.value)


@pytest.mark.parametrize(
    ("limits", "expected_code"),
    [
        ({"max_documents": 1}, "knowledge_document_count_exceeded"),
        ({"max_corpus_bytes": 3}, "knowledge_corpus_too_large"),
    ],
)
def test_aggregate_metadata_rejection_happens_before_any_document_is_opened(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    limits: dict[str, int],
    expected_code: str,
) -> None:
    (tmp_path / "a.md").write_text("12", encoding="utf-8")
    (tmp_path / "b.md").write_text("34", encoding="utf-8")

    def unexpected_open(*_: object, **__: object) -> None:
        raise AssertionError("document content was opened after metadata rejection")

    monkeypatch.setattr(Path, "open", unexpected_open)
    with pytest.raises(KnowledgeLoadError) as captured:
        KnowledgeBase(str(tmp_path), **limits).documents()
    assert captured.value.code == expected_code


def test_aggregate_read_limit_handles_a_file_growing_after_metadata_scan(tmp_path: Path) -> None:
    profile = tmp_path / "profile.md"
    profile.write_text("12", encoding="utf-8")
    knowledge = KnowledgeBase(str(tmp_path), max_corpus_bytes=3)
    root = tmp_path.resolve(strict=True)
    files = knowledge._files(root)

    profile.write_text("1234", encoding="utf-8")

    with pytest.raises(KnowledgeLoadError) as captured:
        knowledge._read(files)
    assert captured.value.code == "knowledge_corpus_too_large"


@pytest.mark.parametrize(
    ("limits", "message"),
    [
        ({"max_document_bytes": 0}, "max_document_bytes"),
        ({"max_documents": 0}, "max_documents"),
        ({"max_corpus_bytes": 0}, "max_corpus_bytes"),
    ],
)
def test_direct_loader_limits_must_be_positive(
    tmp_path: Path,
    limits: dict[str, int],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        KnowledgeBase(str(tmp_path), **limits)


def test_symbolic_linked_document_is_rejected(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside-private.md"
    outside.write_text("private", encoding="utf-8")
    link = tmp_path / "linked.md"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("symbolic links are unavailable on this platform")

    with pytest.raises(KnowledgeLoadError) as captured:
        KnowledgeBase(str(tmp_path)).documents()

    assert captured.value.code == "knowledge_symlink_rejected"


def test_search_preserves_content_below_a_markdown_heading(tmp_path: Path) -> None:
    (tmp_path / "profile.md").write_text(
        "# Profile\n\n## Project planning\nStart with user goals and write Python prototypes.\n",
        encoding="utf-8",
    )

    matches = KnowledgeBase(str(tmp_path)).search("project planning Python")

    assert len(matches) == 1
    assert matches[0].document.path == "profile.md"
    assert matches[0].excerpt == (
        "Project planning\nStart with user goals and write Python prototypes."
    )
    assert matches[0].score == 1.0


def test_search_order_and_limit_are_deterministic(tmp_path: Path) -> None:
    (tmp_path / "b.md").write_text("Alpha Python", encoding="utf-8")
    (tmp_path / "a.md").write_text("Alpha Python", encoding="utf-8")

    matches = KnowledgeBase(str(tmp_path)).search("Alpha Python", limit=1)

    assert [match.document.path for match in matches] == ["a.md"]


@pytest.mark.parametrize("separator", ["\n", "\t", "\r\n", "\u00a0"])
def test_excerpt_uses_whitespace_boundaries_at_both_edges(separator: str) -> None:
    paragraph = ("abcdefghij" + separator) * 200 + "needle " + ("klmnopqrst" + separator) * 200

    excerpt = _excerpt(paragraph, {"needle"})

    assert len(excerpt) <= 1_000
    assert "needle" in excerpt
    assert excerpt.lstrip().startswith("abcdefghij")
    assert excerpt.rstrip().endswith("klmnopqrst")
    assert excerpt == _excerpt(paragraph, {"needle"})


def test_long_excerpt_keeps_late_matching_term(tmp_path: Path) -> None:
    (tmp_path / "late.md").write_text(
        "# Late\n\n" + "filler " * 170 + "UniqueNeedle", encoding="utf-8"
    )

    match = KnowledgeBase(str(tmp_path)).search("UniqueNeedle")[0]

    assert len(match.excerpt) <= 1_000
    assert "UniqueNeedle" in match.excerpt


def test_long_excerpt_keeps_widely_spaced_matches_when_they_fit(tmp_path: Path) -> None:
    (tmp_path / "wide.md").write_text(
        "Alpha " + "filler " * 50 + "Beta " + "filler " * 50 + "Gamma",
        encoding="utf-8",
    )

    match = KnowledgeBase(str(tmp_path)).search("Alpha Beta Gamma")[0]

    assert len(match.excerpt) <= 1_000
    assert all(term in match.excerpt for term in ("Alpha", "Beta", "Gamma"))


def test_long_excerpt_preserves_unicode_match(tmp_path: Path) -> None:
    (tmp_path / "unicode.md").write_text("填充 " * 400 + "Évaluation", encoding="utf-8")

    match = KnowledgeBase(str(tmp_path)).search("évaluation")[0]

    assert len(match.excerpt) <= 1_000
    assert "Évaluation" in match.excerpt


@pytest.mark.parametrize("term", ["Évaluation", "E\u0301valuation"])
@pytest.mark.parametrize("question", ["évaluation", "e\u0301valuation"])
def test_long_excerpt_keeps_composed_and_decomposed_matches(
    tmp_path: Path, term: str, question: str
) -> None:
    paragraph = "filler " * 170 + term + " trailing" * 170
    (tmp_path / "unicode.md").write_text(paragraph, encoding="utf-8")

    matches = KnowledgeBase(str(tmp_path)).search(question)

    assert len(matches) == 1
    assert matches[0].score == 1.0
    assert len(matches[0].excerpt) <= 1_000
    assert term in matches[0].excerpt
    assert matches[0].excerpt in paragraph
    assert normalized_tokens(question) <= normalized_tokens(matches[0].excerpt)


@pytest.mark.parametrize("term", ["检索", "E\u0301valuation"])
def test_long_excerpt_keeps_matches_inside_unspaced_han_text(tmp_path: Path, term: str) -> None:
    paragraph = "填" * 1_100 + term + "充" * 1_100
    (tmp_path / "han.md").write_text(paragraph, encoding="utf-8")

    match = KnowledgeBase(str(tmp_path)).search(term)[0]

    assert len(match.excerpt) <= 1_000
    assert term in match.excerpt
    assert match.excerpt in paragraph
    assert normalized_tokens(term) <= normalized_tokens(match.excerpt)


def test_excerpt_word_boundary_adjustment_does_not_drop_a_match() -> None:
    paragraph = "a" * 51 + " needle " + "b" * 36 + " other " + "c" * 2 + " " + "d" * 20

    excerpt = _excerpt(paragraph, {"needle", "other"}, limit=50)

    assert len(excerpt) <= 50
    assert "needle" in excerpt
    assert "other" in excerpt


@pytest.mark.parametrize(
    ("document_text", "question"),
    [
        ("Expérience en ingénierie et rédaction.", "expérience ingénierie"),
        ("Zuverlässige Systeme lösen größere Probleme.", "zuverlässige größere"),
        ("Automação confiável para produção.", "automação produção"),
        ("Evaluación técnica en español.", "evaluación español"),
    ],
)
def test_search_supports_accented_words(
    tmp_path: Path,
    document_text: str,
    question: str,
) -> None:
    (tmp_path / "profile.md").write_text(document_text, encoding="utf-8")

    matches = KnowledgeBase(str(tmp_path)).search(question)

    assert len(matches) == 1
    assert matches[0].score == 1.0


def test_search_treats_composed_and_decomposed_accents_equally(tmp_path: Path) -> None:
    (tmp_path / "profile.md").write_text(
        "The candidate maintains a résumé for technical interviews.",
        encoding="utf-8",
    )

    matches = KnowledgeBase(str(tmp_path)).search("re\u0301sume\u0301 technical")

    assert len(matches) == 1
    assert matches[0].score == 1.0


def test_search_keeps_han_characters_as_individual_terms(tmp_path: Path) -> None:
    (tmp_path / "profile.md").write_text("可靠的知识检索系统", encoding="utf-8")

    matches = KnowledgeBase(str(tmp_path)).search("可靠检索")

    assert len(matches) == 1
    assert matches[0].score == 1.0


def test_search_ignores_stop_words_instead_of_treating_them_as_evidence(
    tmp_path: Path,
) -> None:
    (tmp_path / "profile.md").write_text(
        "The example agent builds reliable developer tools.", encoding="utf-8"
    )

    assert KnowledgeBase(str(tmp_path)).search("the and") == []
    assert KnowledgeBase(str(tmp_path)).search("What is the capital of France?") == []
    assert KnowledgeBase(str(tmp_path)).search("Is the example agent a doctor?") == []


def test_search_blocks_a_hard_negative_with_shared_vocabulary(tmp_path: Path) -> None:
    (tmp_path / "profile.md").write_text(
        "The example agent verifies project work with automated tests.", encoding="utf-8"
    )

    matches = KnowledgeBase(str(tmp_path)).search(
        "Does the example agent use automated tests to diagnose medical conditions?"
    )

    assert matches == []


def test_search_minimum_score_is_inclusive_and_validated(tmp_path: Path) -> None:
    (tmp_path / "profile.md").write_text("Alpha Python", encoding="utf-8")
    knowledge = KnowledgeBase(str(tmp_path))

    assert len(knowledge.search("Alpha Python Rust", min_score=2 / 3)) == 1
    assert knowledge.search("Alpha Python Rust", min_score=0.67) == []
    with pytest.raises(ValueError, match="min_score"):
        knowledge.search("Alpha", min_score=1.1)


def test_documents_cache_is_reused_and_invalidated_by_corpus_changes(
    tmp_path: Path,
) -> None:
    profile = tmp_path / "profile.md"
    profile.write_text("# Profile\n\nFirst version.", encoding="utf-8")
    knowledge = KnowledgeBase(str(tmp_path))

    first = knowledge.documents()
    second = knowledge.documents()

    assert first is not second
    assert first[0] is second[0]

    profile.write_text("# Profile\n\nA longer second version.", encoding="utf-8")
    changed = knowledge.documents()
    assert changed[0].text.endswith("A longer second version.")
    assert changed[0] is not first[0]

    extra = tmp_path / "extra.md"
    extra.write_text("# Extra\n\nAnother document.", encoding="utf-8")
    assert [document.path for document in knowledge.documents()] == ["extra.md", "profile.md"]

    profile.unlink()
    assert [document.path for document in knowledge.documents()] == ["extra.md"]


def test_cache_refresh_fails_closed_and_recovers_when_aggregate_limits_change_corpus(
    tmp_path: Path,
) -> None:
    profile = tmp_path / "profile.md"
    profile.write_text("1234", encoding="utf-8")
    knowledge = KnowledgeBase(str(tmp_path), max_documents=1, max_corpus_bytes=4)
    assert [document.path for document in knowledge.documents()] == ["profile.md"]

    extra = tmp_path / "extra.md"
    extra.write_text("", encoding="utf-8")
    with pytest.raises(KnowledgeLoadError) as count_error:
        knowledge.documents()
    assert count_error.value.code == "knowledge_document_count_exceeded"

    extra.unlink()
    assert [document.path for document in knowledge.documents()] == ["profile.md"]

    profile.write_text("12345", encoding="utf-8")
    with pytest.raises(KnowledgeLoadError) as byte_error:
        knowledge.documents()
    assert byte_error.value.code == "knowledge_corpus_too_large"

    profile.write_text("12", encoding="utf-8")
    assert knowledge.documents()[0].text == "12"


def test_concurrent_document_reads_publish_one_consistent_cache(tmp_path: Path) -> None:
    (tmp_path / "profile.md").write_text("# Profile\n\nStable content.", encoding="utf-8")
    knowledge = KnowledgeBase(str(tmp_path))

    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(lambda _: knowledge.documents(), range(32)))

    assert all([document.path for document in result] == ["profile.md"] for result in results)
    assert len({id(result[0]) for result in results}) == 1


def test_title_extraction_from_atx_h1() -> None:
    from pathlib import Path

    from app.knowledge import _title

    assert _title(Path("fallback.md"), "   # Valid Indented H1  ") == "Valid Indented H1"
    assert (
        _title(Path("fallback.md"), "# Heading with trailing hashes ###")
        == "Heading with trailing hashes"
    )
    assert _title(Path("fallback.md"), "## H2 is ignored\n# Valid H1") == "Valid H1"
    assert _title(Path("fallback.md"), "    # Four spaces is not H1\n# Valid H1") == "Valid H1"
    assert _title(Path("fallback.md"), "No heading") == "Fallback"


@pytest.mark.parametrize("fence", ["```", "~~~", "````", "~~~~"])
@pytest.mark.parametrize("indent", ["", "   "])
def test_document_title_ignores_fenced_code(tmp_path: Path, fence: str, indent: str) -> None:
    (tmp_path / "profile.md").write_text(
        f"{indent}{fence}sh\n# install dependencies\n\nnpm ci\n"
        f"{indent}{fence}\n\n# Developer Profile\n\nPython prototypes.",
        encoding="utf-8",
    )

    knowledge = KnowledgeBase(str(tmp_path))

    assert knowledge.documents()[0].title == "Developer Profile"
    assert knowledge.search("Python prototypes")[0].document.title == "Developer Profile"


@pytest.mark.parametrize(
    "text",
    [
        "```sh\n# comment\n```",  # Only apparent H1 is fenced.
        "~~~sh\n# comment",  # An unclosed fence extends through the document.
        "````sh\n```\n# comment\n````",  # A shorter fence cannot close the block.
        "~~~sh\n```\n# comment\n~~~",  # The marker type must match.
        "```sh\n``` trailing text\n# comment\n```",  # Closing fences cannot have info strings.
        "~~~sh\n\n# comment\n\n~~~",  # Blank lines do not end the code block.
    ],
)
def test_title_falls_back_when_h1_is_only_inside_fenced_code(text: str) -> None:
    from app.knowledge import _title

    assert _title(Path("fallback-name.md"), text) == "Fallback Name"


@pytest.mark.parametrize("fence", ["```", "~~~"])
def test_title_accepts_longer_closing_fences_with_trailing_whitespace(fence: str) -> None:
    from app.knowledge import _title

    text = f"{fence}sh\n# comment\n{fence * 2} \t\n# Real title"

    assert _title(Path("fallback.md"), text) == "Real title"


@pytest.mark.parametrize("opening", ["    ```sh", "    ~~~sh", "```invalid`info"])
def test_non_fence_lines_do_not_hide_a_following_h1(opening: str) -> None:
    from app.knowledge import _title

    assert _title(Path("fallback.md"), f"{opening}\n# Real title") == "Real title"


@pytest.mark.parametrize("empty_h1", ["#", "#   ", "   #\t", "# ###", "   #\t###  "])
def test_empty_h1_does_not_preempt_a_meaningful_title(empty_h1: str) -> None:
    from app.knowledge import _title

    path = Path("fallback-name.md")
    assert _title(path, f"{empty_h1}\n# Actual title ###") == "Actual title"
    assert _title(path, f"{empty_h1}\n## Lower-level heading") == "Fallback Name"


def test_title_keeps_hashes_that_are_not_closing_markup() -> None:
    from app.knowledge import _title

    assert _title(Path("fallback.md"), "# Why C#?") == "Why C#?"


@pytest.mark.parametrize("opening,closing", [("````python", "`````"), ("~~~sh", "~~~")])
def test_search_keeps_code_comments_literal_across_blank_lines(
    tmp_path: Path, opening: str, closing: str
) -> None:
    (tmp_path / "guide.md").write_text(
        f"# Guide\n\n{opening}\ncommand = 'example'\n\n# sqlite migration note\n\n"
        f"{closing}\n\n## Preserve citations\nBody text for the section.\n",
        encoding="utf-8",
    )
    knowledge = KnowledgeBase(str(tmp_path))

    comments = knowledge.search("sqlite migration")
    assert len(comments) == 1
    assert comments[0].excerpt == "# sqlite migration note"
    headings = knowledge.search("preserve citations")
    assert len(headings) == 1
    assert headings[0].excerpt == "Preserve citations\nBody text for the section."


def _profile(tmp_path: Path) -> KnowledgeBase:
    (tmp_path / "profile.md").write_text(
        "# Profile\n\n"
        "The example agent builds accessible web applications.\n\n"
        "For project planning, the example agent writes acceptance criteria and verifies them "
        "with automated tests.\n\n"
        "The example agent edits code in a terminal editor.\n",
        encoding="utf-8",
    )
    return KnowledgeBase(str(tmp_path))


def test_inflected_question_words_match_their_paragraph_forms(tmp_path: Path) -> None:
    knowledge = _profile(tmp_path)

    matches = knowledge.search("How does the example agent plan projects?")

    assert [match.score for match in matches] == [1.0]
    assert matches[0].excerpt.startswith("For project planning")
    assert (
        knowledge.search("How does the example agent plan projects?", matching=LITERAL_MATCHING)
        == []
    )


def test_question_framing_words_and_possessives_are_not_evidence(tmp_path: Path) -> None:
    knowledge = _profile(tmp_path)
    question = "Can you tell me about the example agent's automated tests?"

    assert [match.score for match in knowledge.search(question)] == [1.0]
    assert knowledge.search(question, matching=LITERAL_MATCHING) == []


def test_partial_match_needs_two_distinctive_shared_terms(tmp_path: Path) -> None:
    knowledge = _profile(tmp_path)
    question = "Does the example agent write poetry?"
    without_guard = replace(INFLECTION_MATCHING, distinctive_support=False)

    # "example" and "agent" are in every paragraph, so "writes" is the only real overlap.
    assert [match.score for match in knowledge.search(question, matching=without_guard)] == [0.75]
    assert knowledge.search(question) == []


def test_partial_match_with_two_distinctive_shared_terms_is_kept(tmp_path: Path) -> None:
    matches = _profile(tmp_path).search("Does the example agent use a terminal editor?")

    assert [match.score for match in matches] == [0.8]
    assert "terminal editor" in matches[0].excerpt


@pytest.mark.parametrize(
    ("query", "overlap", "expected"),
    [
        ({"example", "agent", "plan"}, {"example", "agent", "plan"}, True),
        ({"example", "agent", "write", "poetry"}, {"example", "agent", "write"}, False),
        ({"example", "agent", "write", "poetry"}, {"agent", "write", "poetry"}, True),
    ],
)
def test_distinctive_support_counts_only_terms_outside_the_common_set(
    query: set[str], overlap: set[str], expected: bool
) -> None:
    # A complete match is always supported, even when most of it is common words.
    assert _has_distinctive_support(overlap, query, {"example", "agent"}) is expected


def test_one_paragraph_cannot_make_a_term_common(tmp_path: Path) -> None:
    (tmp_path / "profile.md").write_text("Alpha Python Delta", encoding="utf-8")
    knowledge = KnowledgeBase(str(tmp_path))

    assert [match.score for match in knowledge.search("Alpha Python Delta Rust")] == [0.75]


def test_literal_matching_keeps_the_original_terms(tmp_path: Path) -> None:
    assert LITERAL_MATCHING.terms("The agent's plans") == {"agent", "s", "plans"}
    assert INFLECTION_MATCHING.terms("The agent's plans") == {"agent", "plan"}
    assert INFLECTION_MATCHING.terms("doing being has") == set()


def test_long_excerpt_centers_on_an_inflected_match(tmp_path: Path) -> None:
    paragraph = "filler " * 200 + "planning" + " trailing" * 200
    (tmp_path / "long.md").write_text(paragraph, encoding="utf-8")

    match = KnowledgeBase(str(tmp_path)).search("plans")[0]

    assert len(match.excerpt) <= 1_000
    assert "planning" in match.excerpt


def test_revisit_relocates_an_edited_source_by_inflected_terms(tmp_path: Path) -> None:
    chunks = [f"Gardening notes {index}." for index in range(5)]
    chunks.insert(3, "My telescope is a T-8.")
    (tmp_path / "notes.md").write_text("\n\n".join(chunks), "utf-8")
    knowledge = KnowledgeBase(str(tmp_path))
    references = [("notes.md", "A sentence that was since deleted.")]

    assert "telescope" in knowledge.revisit_sources(references, "telescopes")[0].excerpt
    literal = knowledge.revisit_sources(references, "telescopes", matching=LITERAL_MATCHING)
    assert "telescope" not in literal[0].excerpt


def test_chunks_keep_their_text_and_record_the_headings_of_their_sections() -> None:
    text = (
        "# Weekly routine\n\n"
        "## Mornings\n\n"
        "Review pull requests.\n\n"
        "### Coffee\nGreen tea first.\n\n"
        "```sh\n# a shell comment, not a heading\n```\n\n"
        "## Fridays\n\n"
        "Publish release notes.\n"
    )

    # A heading on its own block is not a chunk, but it labels the chunks below it
    # until a heading of the same or a higher level starts another section.
    assert [(chunk.text, chunk.headings) for chunk in _content_chunks(text)] == [
        ("Review pull requests.", ("Weekly routine", "Mornings")),
        ("Coffee\nGreen tea first.", ("Weekly routine", "Mornings", "Coffee")),
        (
            "```sh\n# a shell comment, not a heading\n```",
            ("Weekly routine", "Mornings", "Coffee"),
        ),
        ("Publish release notes.", ("Weekly routine", "Fridays")),
    ]


def _routine(tmp_path: Path) -> KnowledgeBase:
    (tmp_path / "routine.md").write_text(
        "# Weekly routine\n\n"
        "On weekday mornings the example agent reviews open pull requests.\n\n"
        "## Fridays\n\n"
        "Every Friday the example agent publishes release notes.\n",
        encoding="utf-8",
    )
    (tmp_path / "tools.md").write_text(
        "# Tools\n\nThe example agent edits code in a terminal editor.\n", encoding="utf-8"
    )
    return KnowledgeBase(str(tmp_path))


def test_section_heading_terms_count_for_a_paragraph_but_stay_out_of_its_excerpt(
    tmp_path: Path,
) -> None:
    knowledge = _routine(tmp_path)
    question = "What is the example agent's morning routine?"

    matches = knowledge.search(question)

    assert [(match.document.path, match.score) for match in matches] == [("routine.md", 1.0)]
    assert matches[0].excerpt == "On weekday mornings the example agent reviews open pull requests."
    # The measured baseline never reads headings, so "routine" is missing there.
    assert knowledge.search(question, matching=LITERAL_MATCHING) == []


def test_a_heading_gives_no_context_to_a_sibling_section(tmp_path: Path) -> None:
    (tmp_path / "garden.md").write_text(
        "# Garden\n\n"
        "## Tomatoes\n\nWater them every morning.\n\n"
        "## Roses\n\nPrune them in March.\n",
        encoding="utf-8",
    )
    knowledge = KnowledgeBase(str(tmp_path))

    assert [match.excerpt for match in knowledge.search("When are tomatoes watered?")] == [
        "Water them every morning."
    ]
    assert knowledge.search("When are roses watered?") == []


def test_title_words_most_paragraphs_share_are_not_distinctive_support(tmp_path: Path) -> None:
    (tmp_path / "profile.md").write_text(
        "# Example profile\n\n"
        "This repository contains fictional sample content.\n\n"
        "The example agent builds accessible web applications.\n\n"
        "The example agent verifies its work with automated tests.\n",
        encoding="utf-8",
    )
    knowledge = KnowledgeBase(str(tmp_path))
    question = "Is poetry in the example agent profile?"
    headings_without_guard = replace(LITERAL_MATCHING, heading_context=True)

    # The title lends "example" and "profile" to every paragraph, so without the guard
    # three of the four question terms cover both paragraphs about the agent.
    scores = [match.score for match in knowledge.search(question, matching=headings_without_guard)]
    assert scores == [0.75, 0.75]
    assert knowledge.search(question) == []
    assert knowledge.search(question, matching=LITERAL_MATCHING) == []


def test_long_excerpt_stays_in_its_paragraph_when_a_term_comes_from_the_heading(
    tmp_path: Path,
) -> None:
    paragraph = "filler " * 200 + "UniqueNeedle" + " trailing" * 200
    (tmp_path / "long.md").write_text(f"# Routine\n\n{paragraph}", encoding="utf-8")

    match = KnowledgeBase(str(tmp_path)).search("routine UniqueNeedle")[0]

    assert match.score == 1.0
    assert len(match.excerpt) <= 1_000
    assert "UniqueNeedle" in match.excerpt
    assert match.excerpt in paragraph


def test_revisit_locates_an_excerpt_that_search_found_through_its_heading(
    tmp_path: Path,
) -> None:
    knowledge = _routine(tmp_path)
    found = knowledge.search("What is the example agent's morning routine?")[0]

    revisited = knowledge.revisit_sources([("routine.md", found.excerpt)], "Why?")

    # Headings are not part of the located text, so the window joins the two paragraphs.
    assert [match.excerpt for match in revisited] == [
        "On weekday mornings the example agent reviews open pull requests.\n\n"
        "Every Friday the example agent publishes release notes."
    ]


def test_revisit_relocates_an_edited_source_by_its_section_heading(tmp_path: Path) -> None:
    sections = [f"## Garden {index}\n\nGardening notes {index}." for index in range(5)]
    sections.insert(3, "## Telescopes\n\nMy mount fits the balcony.")
    (tmp_path / "notes.md").write_text("\n\n".join(sections), "utf-8")
    knowledge = KnowledgeBase(str(tmp_path))
    references = [("notes.md", "A sentence that was since deleted.")]

    assert "balcony" in knowledge.revisit_sources(references, "telescopes")[0].excerpt
    literal = knowledge.revisit_sources(references, "telescopes", matching=LITERAL_MATCHING)
    assert "balcony" not in literal[0].excerpt


def test_question_framing_words_include_am_and_know() -> None:
    assert INFLECTION_MATCHING.terms("What do you know about my planning?") == {"plan"}
    assert RECORD_MATCHING.terms("What languages am I studying?") == {"languag", "studi"}


PLANNING_RECORD = "profile.planning: Plans projects in two-week cycles"


def test_record_folding_completes_a_match() -> None:
    query = RecordQuery.of("How do I plan projects?", RECORD_MATCHING)
    exact = replace(RECORD_MATCHING, fold_inflections=False)

    assert query.overlap(PLANNING_RECORD, RECORD_MATCHING) == (
        1.0,
        frozenset({"plan", "project"}),
    )
    assert RecordQuery.of("How do I plan projects?", exact).overlap(PLANNING_RECORD, exact) == (
        0.5,
        frozenset({"projects"}),
    )


def test_record_partial_match_counts_exact_words_only() -> None:
    query = RecordQuery.of("Do I plan two-week holidays?", RECORD_MATCHING)
    folded_partial = replace(RECORD_MATCHING, exact_partial_matches=False)

    # "plan" meets "Plans" only once folded, so the partial match shares two of four words.
    assert query.overlap(PLANNING_RECORD, RECORD_MATCHING) == (0.5, frozenset({"two", "week"}))
    assert query.overlap(PLANNING_RECORD, folded_partial) == (
        0.75,
        frozenset({"plan", "two", "week"}),
    )


def test_record_query_removes_alias_terms_in_both_forms() -> None:
    query = RecordQuery.of("Who leads the Hiking Club?", RECORD_MATCHING)

    assert query.without("Hiking Club", RECORD_MATCHING) == RecordQuery(
        frozenset({"leads"}), frozenset({"lead"})
    )
    assert query.minus({"club"}) == RecordQuery(
        frozenset({"leads", "hiking"}), frozenset({"lead", "hike"})
    )

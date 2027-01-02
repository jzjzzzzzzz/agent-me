import importlib.util
from pathlib import Path

import pytest

CHECK_DOCS_PATH = Path(__file__).resolve().parents[2] / "scripts" / "check_docs.py"
CHECK_DOCS_SPEC = importlib.util.spec_from_file_location("check_docs", CHECK_DOCS_PATH)
assert CHECK_DOCS_SPEC is not None and CHECK_DOCS_SPEC.loader is not None
check_docs = importlib.util.module_from_spec(CHECK_DOCS_SPEC)
CHECK_DOCS_SPEC.loader.exec_module(check_docs)


@pytest.mark.parametrize(
    "opening,closing",
    [("```", "```"), ("```markdown", "````"), ("~~~", "~~~"), ("   ~~~~markdown", "  ~~~~~\t")],
)
def test_fenced_examples_are_not_links(tmp_path: Path, monkeypatch, opening, closing) -> None:
    source = tmp_path / "source.md"
    source.write_text(
        f"# Present\n{opening}\n[example](missing.md)\n[anchor](#absent)\n"
        "[outside](../outside.md)\n[owner](https://github.com/wrong/agent-me)\n"
        f"{closing}\n[valid](#present)\n[broken](real-missing.md)\n[anchor](#real-absent)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(check_docs, "ROOT", tmp_path)
    assert check_docs.validate_file(source) == [
        "source.md: missing local link: real-missing.md",
        "source.md: missing Markdown anchor in source.md: #real-absent",
    ]


@pytest.mark.parametrize(
    "span",
    [
        "`[example](missing.md)`",
        "``[example](missing.md)``",
        "```Use `[example](missing.md)` syntax```",
    ],
)
def test_inline_code_examples_are_not_links(tmp_path: Path, monkeypatch, span) -> None:
    source = tmp_path / "source.md"
    source.write_text(f"Use {span}.\n", encoding="utf-8")
    monkeypatch.setattr(check_docs, "ROOT", tmp_path)

    assert check_docs.validate_file(source) == []


def test_inline_code_does_not_hide_adjacent_links(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "source.md"
    source.write_text(
        "Use `[example](missing.md)`, then follow [broken](real-missing.md).\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(check_docs, "ROOT", tmp_path)

    assert check_docs.validate_file(source) == ["source.md: missing local link: real-missing.md"]


def test_inline_code_does_not_join_link_fragments(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "source.md"
    source.write_text("[not a link]`example`(missing.md)\n", encoding="utf-8")
    monkeypatch.setattr(check_docs, "ROOT", tmp_path)

    assert check_docs.validate_file(source) == []


def test_unmatched_backticks_do_not_hide_later_links(tmp_path: Path, monkeypatch) -> None:
    source = tmp_path / "source.md"
    source.write_text(
        "Use `[first](first-missing.md) as syntax.\n[second](second-missing.md)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(check_docs, "ROOT", tmp_path)

    assert check_docs.validate_file(source) == [
        "source.md: missing local link: first-missing.md",
        "source.md: missing local link: second-missing.md",
    ]


@pytest.mark.parametrize("false_close", ["```", "~~~~", "```` extra", "    ````"])
def test_only_matching_fences_close_examples(tmp_path: Path, monkeypatch, false_close) -> None:
    source = tmp_path / "source.md"
    source.write_text(
        f"````markdown\n{false_close}\n[example](missing.md)\n# Hidden\n"
        "````\n[broken](after.md)\n# Visible\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(check_docs, "ROOT", tmp_path)
    assert check_docs.validate_file(source) == ["source.md: missing local link: after.md"]
    assert check_docs.heading_anchors(source.read_text()) == {"visible"}


@pytest.mark.parametrize("opening", ["```python", "~~~markdown"])
def test_unclosed_fence_keeps_merge_marker_check(tmp_path: Path, monkeypatch, opening) -> None:
    source = tmp_path / "source.md"
    source.write_text(
        f"[broken](before.md)\n{opening}\n[example](missing.md)\n<<<<<<< ours\n# Hidden\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(check_docs, "ROOT", tmp_path)
    assert check_docs.validate_file(source) == [
        "source.md: unresolved merge marker <<<<<<<",
        "source.md: missing local link: before.md",
    ]
    assert check_docs.heading_anchors(source.read_text()) == set()


def test_fence_removal_does_not_create_setext_heading() -> None:
    assert check_docs.markdown_headings("Not a heading\n```\nexample\n```\n---\n") == []


def test_heading_anchors_follow_github_slug_rules() -> None:
    text = (
        "# API: v2.0 — What's New?\n"
        "## Привет non-latin 你好\n"
        "## This'll be a _Helpful_ Section\n"
        "## heading with an _ underscore\n"
        "## I ♥ unicode\n"
        "## 😄 emoji\n"
        "## Trimmed heading   \n"
        "## Repeat\n"
        "## Repeat\n"
        "## Repeat\n"
        "## Echo\n"
        "## Echo\n"
        "## Echo 1\n"
        "## Echo-1\n"
        "## Echo\n"
        "Setext heading\n"
        "---------------\n"
        "```markdown\n"
        "# Not a heading\n"
        "```\n"
    )

    assert check_docs.heading_anchors(text) == {
        "api-v20--whats-new",
        "привет-non-latin-你好",
        "thisll-be-a-helpful-section",
        "heading-with-an-_-underscore",
        "i--unicode",
        "-emoji",
        "trimmed-heading",
        "repeat",
        "repeat-1",
        "repeat-2",
        "echo",
        "echo-1",
        "echo-1-1",
        "echo-1-2",
        "echo-2",
        "setext-heading",
    }


def test_valid_same_file_cross_file_and_percent_encoded_fragments_pass(
    tmp_path: Path, monkeypatch
) -> None:
    source = tmp_path / "source.md"
    target = tmp_path / "guide.md"
    source.write_text(
        "# Local heading\n\n"
        "[same file](#local-heading)\n"
        "[cross file](guide.md#api-v20--whats-new)\n"
        "[encoded Unicode](guide.md#%E4%BD%A0%E5%A5%BD-%E4%B8%96%E7%95%8C)\n"
        "[duplicate](guide.md#repeat-1)\n"
        "[external](https://example.com/guide.md#missing)\n"
        "[image](diagram.png#missing)\n",
        encoding="utf-8",
    )
    target.write_text(
        "# API: v2.0 — What's New?\n\n## 你好 世界\n\n## Repeat\n\n## Repeat\n",
        encoding="utf-8",
    )
    (tmp_path / "diagram.png").write_bytes(b"image")
    monkeypatch.setattr(check_docs, "ROOT", tmp_path)

    assert check_docs.validate_file(source) == []


def test_missing_fragments_name_source_destination_and_fragment(
    tmp_path: Path, monkeypatch
) -> None:
    source = tmp_path / "source.md"
    target = tmp_path / "guide.md"
    source.write_text(
        "# Present\n\n[missing same](#missing-same)\n[missing cross](guide.md#missing-cross)\n",
        encoding="utf-8",
    )
    target.write_text("# Present\n", encoding="utf-8")
    monkeypatch.setattr(check_docs, "ROOT", tmp_path)

    assert check_docs.validate_file(source) == [
        "source.md: missing Markdown anchor in source.md: #missing-same",
        "source.md: missing Markdown anchor in guide.md: #missing-cross",
    ]


def test_existing_file_owner_traversal_and_merge_marker_checks_remain(
    tmp_path: Path, monkeypatch
) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    source = docs / "source.md"
    source.write_text(
        "<<<<<<< ours\n"
        "[missing](missing.md)\n"
        "[outside](../../outside.md)\n"
        "[owner](https://github.com/not-the-owner/agent-me)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(check_docs, "ROOT", tmp_path)
    source_name = str(Path("docs") / "source.md")

    assert check_docs.validate_file(source) == [
        f"{source_name}: unresolved merge marker <<<<<<<",
        f"{source_name}: missing local link: missing.md",
        f"{source_name}: link leaves repository: ../../outside.md",
        f"{source_name}: unexpected GitHub owner in https://github.com/not-the-owner/agent-me",
    ]


def test_repository_docs_do_not_walk_owner_workspace_or_browser_artifacts(tmp_path, monkeypatch):
    (tmp_path / "docs").mkdir()
    public = tmp_path / "docs" / "public.md"
    public.write_text("# Public documentation\n", encoding="utf-8")
    for name in ("private", "test-results", "playwright-report", "node_modules", ".hidden"):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "unrelated.md").write_text(
            "[not repository documentation](missing.md)", encoding="utf-8"
        )
    monkeypatch.setattr(check_docs, "ROOT", tmp_path)
    assert check_docs.markdown_files() == [public]


def test_angle_delimited_destinations_keep_spaces_and_optional_titles(tmp_path, monkeypatch):
    source = tmp_path / "source.md"
    source.write_text(
        '[self](<>)\n[space only]( )\n[install](<setup guide.md#install> "Guide")\n'
        "[missing](<missing guide.md>)\n",
        encoding="utf-8",
    )
    (tmp_path / "setup guide.md").write_text("# Install\n", encoding="utf-8")
    monkeypatch.setattr(check_docs, "ROOT", tmp_path)

    assert check_docs.validate_file(source) == ["source.md: missing local link: missing guide.md"]


def test_queries_do_not_change_the_local_target_path_or_heading(tmp_path, monkeypatch):
    source = tmp_path / "source.md"
    source.write_text(
        "# Source\n"
        "[same page](?plain=1#source)\n"
        "[cross page](guide.md?plain=1#install)\n"
        "[broken](missing.md?plain=1)\n"
        "[bad section](guide.md?plain=1#absent)\n",
        encoding="utf-8",
    )
    (tmp_path / "guide.md").write_text("# Install\n", encoding="utf-8")
    monkeypatch.setattr(check_docs, "ROOT", tmp_path)

    assert check_docs.validate_file(source) == [
        "source.md: missing local link: missing.md",
        "source.md: missing Markdown anchor in guide.md: #absent",
    ]


def test_url_encoded_question_mark_remains_part_of_the_filename():
    assert check_docs.destination_parts("why%3F.md?plain=1#intro") == ("why%3F.md", "intro")


def test_invalid_backtick_fence_does_not_hide_links_or_headings(tmp_path, monkeypatch):
    source = tmp_path / "source.md"
    source.write_text("```invalid`info\n# Visible\n\n[broken](missing.md)\n", encoding="utf-8")
    monkeypatch.setattr(check_docs, "ROOT", tmp_path)

    assert check_docs.validate_file(source) == ["source.md: missing local link: missing.md"]
    assert check_docs.heading_anchors(source.read_text(encoding="utf-8")) == {"visible"}


def test_tilde_fence_can_have_backticks_in_its_info_string():
    assert check_docs.heading_anchors("~~~some`info\n# Hidden\n~~~\n# Visible\n") == {"visible"}


def test_setext_heading_is_not_a_merge_conflict(tmp_path, monkeypatch):
    source = tmp_path / "source.md"
    source.write_text("A valid title\n=============\n\n[back](#a-valid-title)\n", encoding="utf-8")
    monkeypatch.setattr(check_docs, "ROOT", tmp_path)

    assert check_docs.validate_file(source) == []


def test_real_conflict_is_reported_even_with_a_setext_underline(tmp_path, monkeypatch):
    source = tmp_path / "source.md"
    source.write_text(
        "A valid title\n=============\n\n<<<<<<< HEAD\nours\n=======\ntheirs\n>>>>>>> topic\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(check_docs, "ROOT", tmp_path)

    assert check_docs.validate_file(source) == [
        "source.md: unresolved merge marker <<<<<<<",
        "source.md: unresolved merge marker >>>>>>>",
    ]


def test_course_requires_visible_sections_and_accepts_subtitles(tmp_path, monkeypatch):
    monkeypatch.setattr(check_docs, "ROOT", tmp_path)
    monkeypatch.setattr(check_docs, "LESSONS", ("00-fixture",))
    monkeypatch.setattr(check_docs, "ENGLISH_SECTIONS", ("## Exercises", "## Further reading"))
    monkeypatch.setattr(check_docs, "CHINESE_SECTIONS", ("## 练习", "## 延伸阅读"))
    english = tmp_path / "course" / "00-fixture" / "README.md"
    chinese = tmp_path / "course" / "translations" / "zh-CN" / "00-fixture" / "README.md"
    for path in (english, chinese):
        path.parent.mkdir(parents=True)

    english.write_text(
        "## ExercisesArchive\n   ## Further reading: References ###\n\n"
        "```md\n## Exercises\n**Time:** 10 minutes\n```\n",
        encoding="utf-8",
    )
    chinese.write_text("**时间：** 10 分钟\n\n## 练习：示例\n##\t延伸阅读\n", encoding="utf-8")
    assert check_docs.validate_course() == [
        f"{english.relative_to(tmp_path)}: missing required section ## Exercises",
        f"{english.relative_to(tmp_path)}: missing time metadata",
    ]

    english.write_text(
        "**Time:** 10 minutes\n\n## Exercises\n## Further reading: References\n", encoding="utf-8"
    )
    assert check_docs.validate_course() == []


@pytest.mark.parametrize(
    "page,repo,allowed",
    [
        ("docs/ecosystem/README.md", "PermutationResearch/agent-me", True),
        ("docs/ecosystem/README.zh-CN.md", "Pesach85/agent-me", True),
        ("docs/ecosystem/README.md", "unlisted/agent-me", False),
        ("docs/ecosystem/README.md", "PermutationResearch/human-api", False),
        ("docs/ecosystem/submit.md", "PermutationResearch/agent-me", False),
        ("README.md", "PermutationResearch/agent-me", False),
    ],
)
def test_same_name_citations_are_scoped_to_reviewed_directories(
    tmp_path, monkeypatch, page, repo, allowed
):
    monkeypatch.setattr(check_docs, "ROOT", tmp_path)
    source = tmp_path / page
    source.parent.mkdir(parents=True, exist_ok=True)
    url = f"https://github.com/{repo}/pull/1"
    source.write_text(f"[Evidence]({url})", encoding="utf-8")
    expected = [] if allowed else [f"{Path(page)}: unexpected GitHub owner in {url}"]
    assert check_docs.validate_file(source) == expected

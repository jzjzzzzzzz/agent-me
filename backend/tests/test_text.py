import pytest

from app.knowledge import INFLECTION_MATCHING, RECORD_MATCHING, RecordQuery
from app.text import (
    IRREGULAR_FORMS,
    QUESTION_STOP_WORDS,
    fold_inflection,
    match_terms,
    normalized_tokens,
    token_spans,
)


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("", []),
        ("\u0301 _ !", []),
        ("E\u0301valuation", [(0, 11)]),
        ("a\u0301\u0327_b", [(0, 3), (4, 5)]),
        ("填E\u0301valuation检索", [(0, 1), (1, 12), (12, 13), (13, 14)]),
        ("नमस्ते Python42", [(0, 6), (7, 15)]),
    ],
)
def test_token_spans_preserve_original_offsets(value: str, expected: list[tuple[int, int]]) -> None:
    assert list(token_spans(value)) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("", set()),
        ("\u0301 _ !", set()),
        ("Évaluation E\u0301valuation", {"évaluation"}),
        ("İstanbul", {"i\u0307stanbul"}),
        ("Straße ＰＹＴＨＯＮ ﬃ ½", {"strasse", "python", "ffi", "1", "2"}),
        ("填E\u0301valuation检索", {"填", "évaluation", "检", "索"}),
        ("नमस्ते Python42", {"नमस्ते", "python42"}),
    ],
)
def test_normalized_tokens_keep_existing_unicode_semantics(value: str, expected: set[str]) -> None:
    assert normalized_tokens(value) == expected


# Keys produced by the official Snowball 3.0.1 English stemmer with its derivational
# Steps 2-4 disabled. fold_inflection reproduces those inflectional steps exactly.
SNOWBALL_INFLECTIONAL_KEYS = {
    "plan": "plan",
    "plans": "plan",
    "planned": "plan",
    "planning": "plan",
    "test": "test",
    "tests": "test",
    "tested": "test",
    "testing": "test",
    "build": "build",
    "builds": "build",
    "building": "build",
    "write": "write",
    "writes": "write",
    "writing": "write",
    "prefer": "prefer",
    "prefers": "prefer",
    "preferred": "prefer",
    "preferring": "prefer",
    "verify": "verifi",
    "verifies": "verifi",
    "verified": "verifi",
    "verifying": "verifi",
    "use": "use",
    "uses": "use",
    "used": "use",
    "using": "use",
    "create": "creat",
    "creates": "creat",
    "created": "creat",
    "creating": "creat",
    "manage": "manag",
    "manages": "manag",
    "managed": "manag",
    "managing": "manag",
    "study": "studi",
    "studies": "studi",
    "studied": "studi",
    "studying": "studi",
    "hope": "hope",
    "hoped": "hope",
    "hoping": "hope",
    "hop": "hop",
    "hopped": "hop",
    "hopping": "hop",
    "agree": "agre",
    "agreed": "agre",
    "agreeing": "agre",
    "control": "control",
    "controlled": "control",
    "controlling": "control",
    "dying": "die",
    "lying": "lie",
    "tying": "tie",
    "skies": "sky",
    "sky": "sky",
    "news": "news",
    "succeeded": "succeed",
    "proceeding": "proceed",
    "exceeds": "exceed",
    "inning": "inning",
    "outings": "outing",
    "cannings": "canning",
    "evening": "evening",
    "herrings": "herring",
    "earrings": "earring",
    "added": "add",
    "eggs": "egg",
    "off": "off",
    "odd": "odd",
    "generously": "generousli",
    "generate": "generat",
    "general": "general",
    "generally": "generalli",
    "communities": "communiti",
    "emerged": "emerg",
    "later": "later",
    "lateral": "lateral",
    "organs": "organ",
    "pasting": "paste",
    "universe": "univers",
    "universal": "universal",
    "accessible": "accessibl",
    "accessibility": "accessibiliti",
    "testable": "testabl",
    "caresses": "caress",
    "ponies": "poni",
    "ties": "tie",
    "cries": "cri",
    "gas": "gas",
    "gaps": "gap",
    "kiwis": "kiwi",
    "this": "this",
    "was": "was",
    "has": "has",
    "does": "doe",
    "doing": "do",
    "being": "be",
    "lie": "lie",
    "flies": "fli",
    "flying": "fli",
    "happy": "happi",
    "happiness": "happiness",
    "cats": "cat",
    "agreement": "agreement",
    "agreeably": "agreeabli",
    "fully": "fulli",
}


@pytest.mark.parametrize(("word", "key"), sorted(SNOWBALL_INFLECTIONAL_KEYS.items()))
def test_fold_inflection_matches_the_snowball_inflectional_steps(word: str, key: str) -> None:
    assert fold_inflection(word) == key


@pytest.mark.parametrize(
    "family",
    [
        ("plan", "plans", "planned", "planning"),
        ("verify", "verifies", "verified", "verifying"),
        ("study", "studies", "studied", "studying"),
        ("manage", "manages", "managed", "managing"),
        ("prefer", "prefers", "preferred", "preferring"),
        ("die", "dies", "died", "dying"),
    ],
)
def test_regular_inflections_share_one_key(family: tuple[str, ...]) -> None:
    assert len({fold_inflection(word) for word in family}) == 1


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("hope", "hop"),
        ("news", "new"),
        ("sky", "ski"),
        ("evening", "even"),
        ("inning", "inn"),
        ("testable", "test"),
        ("accessible", "accessibility"),
        ("general", "generate"),
        ("wrote", "write"),
        ("written", "write"),
    ],
)
def test_different_words_derivations_and_irregular_forms_stay_apart(
    first: str, second: str
) -> None:
    assert fold_inflection(first) != fold_inflection(second)


@pytest.mark.parametrize(
    "term", ["", "go", "ai", "v2", "2024", "Plans", "résumé", "naïve", "检", "plan_s"]
)
def test_only_lowercase_ascii_words_of_three_or_more_letters_are_folded(term: str) -> None:
    assert fold_inflection(term) == term


def test_match_terms_fold_after_unicode_normalization() -> None:
    assert match_terms("PLANNING plans, Planned") == {"plan"}
    assert match_terms("\uff30\uff4c\uff41\uff4e\uff4e\uff49\uff4e\uff47") == {"plan"}
    assert match_terms("检索 retrieval") == {"检", "索", "retrieval"}


def test_irregular_forms_meet_the_word_they_inflect_in_owner_records_only() -> None:
    for form, word in IRREGULAR_FORMS.items():
        # The mapped form shares its term with the word and its regular inflections.
        assert RECORD_MATCHING.terms(form) == RECORD_MATCHING.terms(word), form
        assert form != word and word not in IRREGULAR_FORMS
        assert not {form, word} & QUESTION_STOP_WORDS
    assert RECORD_MATCHING.terms("Ran, running, runs") == {"run"}
    assert RECORD_MATCHING.terms("went gone goes going") == {"go"}
    assert RECORD_MATCHING.terms("children") == RECORD_MATCHING.terms("child")
    # Forms that are often another word are not listed.
    assert not {"found", "rose", "lay", "wound", "thought"} & set(IRREGULAR_FORMS)
    # Public Markdown search keeps its measured behavior.
    assert INFLECTION_MATCHING.terms("ran") != INFLECTION_MATCHING.terms("run")
    assert fold_inflection("wrote") != fold_inflection("write")


def test_an_irregular_form_completes_a_match_but_never_makes_a_partial_one() -> None:
    record = "profile.exercise: Ran a half marathon in May"
    full, _ = RecordQuery.of("Do I run marathons?", RECORD_MATCHING).overlap(
        record, RECORD_MATCHING
    )
    assert full == 1.0
    # "run" and "May" are shared, "restaurant" is not: only the exact word "May" counts.
    partial, shared = RecordQuery.of("Did I run a restaurant in May?", RECORD_MATCHING).overlap(
        record, RECORD_MATCHING
    )
    assert partial < 0.75 and shared == {"may"}

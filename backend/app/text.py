from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator
from functools import lru_cache


def _is_han(character: str) -> bool:
    codepoint = ord(character)
    return 0x3400 <= codepoint <= 0x9FFF


def token_spans(value: str) -> Iterator[tuple[int, int]]:
    """Yield word/Han boundaries as offsets into the supplied, unchanged text.

    Combining marks belong to the preceding word. Each Han character is a
    separate term, including when adjacent to a non-Han word.
    """
    start: int | None = None
    for index, character in enumerate(value):
        if _is_han(character):
            if start is not None:
                yield start, index
                start = None
            yield index, index + 1
        elif character.isalnum():
            if start is None:
                start = index
        elif unicodedata.category(character).startswith("M") and start is not None:
            continue
        elif start is not None:
            yield start, index
            start = None

    if start is not None:
        yield start, len(value)


def normalized_tokens(value: str) -> set[str]:
    """Return deterministic search terms after NFKC normalization and case folding.

    Letters and numbers stay grouped into words. Combining marks stay attached to
    the word they modify, while Han characters remain individual terms so the
    reference implementation's existing CJK matching behavior does not change.
    """

    normalized = unicodedata.normalize("NFKC", value).casefold()
    return {normalized[start:end] for start, end in token_spans(normalized)}


# Words that frame a question ("Can you tell me about ...?", "What do you know
# about my ...?") rather than name its topic. Public retrieval, private chat recall
# and personal retrieval share this list so a question is reduced to the same
# content words on every path. "s" is the possessive left behind when the tokenizer
# splits "agent's".
QUESTION_STOP_WORDS = frozenset(
    (
        "a am an and are as at be by can could did do does for from had has have how i in is it "
        "know me my of on or please remember s tell that the this to was what when where which "
        "who why will with would you your about"
    ).split()
)

# Han characters that frame a question or a sentence rather than name its topic. Each Han
# character is its own term, so these are dropped one character at a time.
HAN_FILLERS = frozenset("的了吗嗎呢吧是我你他她它们們啊呀")

# Chinese words that ask a question rather than name its topic, longest first so that
# 什么时候 is removed whole. They are removed from a question as words, not as characters,
# so 里 stays in 里程 when 哪里 is removed.
HAN_QUESTION_WORDS = (
    "什么时候",
    "什麼時候",
    "为什么",
    "為什麼",
    "有没有",
    "有沒有",
    "是不是",
    "怎么样",
    "怎麼樣",
    "告诉我",
    "告訴我",
    "什么",
    "什麼",
    "哪里",
    "哪裡",
    "哪儿",
    "哪兒",
    "哪些",
    "哪个",
    "哪個",
    "怎么",
    "怎麼",
    "怎样",
    "怎樣",
    "如何",
    "多少",
    "是否",
    "请问",
    "請問",
    "谁",
    "誰",
    "哪",
)


def without_han_question_words(value: str) -> str:
    """Return a question with its Chinese question words replaced by spaces."""
    for word in HAN_QUESTION_WORDS:
        if word in value:
            value = value.replace(word, " ")
    return value


# English forms that inflection folding cannot reach, as the word they inflect: irregular
# past tenses and participles of common verbs, and a few irregular plurals. Owner records
# read it (``TermMatching.irregular_forms``); public Markdown search does not.
#
# A form is listed only when it is rarely anything else. "found" (find, or to found),
# "rose", "lay", "wound", "bore" and "thought" are left out, and so is a form whose word
# is a framing word ("did", "had", "knew", "told").
IRREGULAR_FORMS = {
    form: word
    for word, forms in (
        ("become", "became"),
        ("begin", "began begun"),
        ("bend", "bent"),
        ("blow", "blew blown"),
        ("break", "broke broken"),
        ("bring", "brought"),
        ("build", "built"),
        ("burn", "burnt"),
        ("buy", "bought"),
        ("catch", "caught"),
        ("child", "children"),
        ("choose", "chose chosen"),
        ("come", "came"),
        ("deal", "dealt"),
        ("dig", "dug"),
        ("draw", "drew drawn"),
        ("dream", "dreamt"),
        ("drink", "drank"),
        ("drive", "drove driven"),
        ("eat", "ate eaten"),
        ("fall", "fell fallen"),
        ("feed", "fed"),
        ("feel", "felt"),
        ("fight", "fought"),
        ("flee", "fled"),
        ("fly", "flew flown"),
        ("foot", "feet"),
        ("forget", "forgot forgotten"),
        ("forgive", "forgave forgiven"),
        ("freeze", "froze frozen"),
        ("get", "got gotten"),
        ("give", "gave given"),
        ("go", "goes went gone"),
        ("grow", "grew grown"),
        ("hang", "hung"),
        ("hear", "heard"),
        ("hide", "hid hidden"),
        ("hold", "held"),
        ("keep", "kept"),
        ("lay", "laid"),
        ("lead", "led"),
        ("learn", "learnt"),
        ("leave", "left"),
        ("lend", "lent"),
        ("lose", "lost"),
        ("make", "made"),
        ("man", "men"),
        ("mean", "meant"),
        ("meet", "met"),
        ("mouse", "mice"),
        ("overcome", "overcame"),
        ("pay", "paid"),
        ("rebuild", "rebuilt"),
        ("rewrite", "rewrote rewritten"),
        ("ride", "rode ridden"),
        ("run", "ran"),
        ("say", "said"),
        ("see", "saw seen"),
        ("seek", "sought"),
        ("sell", "sold"),
        ("send", "sent"),
        ("shake", "shook shaken"),
        ("sing", "sang sung"),
        ("sit", "sat"),
        ("sleep", "slept"),
        ("speak", "spoke spoken"),
        ("spend", "spent"),
        ("spin", "spun"),
        ("stand", "stood"),
        ("steal", "stole stolen"),
        ("stick", "stuck"),
        ("strike", "struck"),
        ("sweep", "swept"),
        ("swim", "swam swum"),
        ("swing", "swung"),
        ("take", "took taken"),
        ("teach", "taught"),
        ("throw", "threw thrown"),
        ("tooth", "teeth"),
        ("undertake", "undertook undertaken"),
        ("understand", "understood"),
        ("wake", "woke woken"),
        ("wear", "wore worn"),
        ("win", "won"),
        ("withdraw", "withdrew withdrawn"),
        ("woman", "women"),
        ("write", "wrote written"),
    )
    for form in forms.split()
}


# Conservative English inflection folding.
#
# The rules reproduce the inflectional parts of the Snowball English ("Porter2")
# stemmer, as generated by Snowball 3.0.1: its exceptional forms, prelude, regions,
# Step 1a (plural/third-person -s), Step 1b (-ed/-ing), Step 1c (final -y) and
# Step 5 (final -e/-ll). The derivational Steps 2-4 are deliberately omitted:
# suffixes such as -ation, -ness or -able change meaning more often than inflections
# do, so "accessible"/"accessibility" and "general"/"generate" stay distinct.
# See https://snowballstem.org/algorithms/english/stemmer.html.
_VOWELS = frozenset("aeiouy")
_DOUBLES = frozenset({"bb", "dd", "ff", "gg", "mm", "nn", "pp", "rr", "tt"})
_FOLDABLE = re.compile(r"[a-z]{3,}")
_EXCEPTIONAL_FORMS = {
    "skies": "sky",
    "idly": "idl",
    "gently": "gentl",
    "ugly": "ugli",
    "early": "earli",
    "only": "onli",
    "singly": "singl",
    "andes": "andes",
    "atlas": "atlas",
    "bias": "bias",
    "cosmos": "cosmos",
    "howe": "howe",
    "news": "news",
    "sky": "sky",
}
_R1_PREFIXES = ("arsen", "commun", "emerg", "gener", "later", "organ", "past", "univers")
# Words that keep "eed" or "ing" because removing it would merge unrelated words.
_EED_KEPT_AFTER = frozenset({"succ", "proc", "exc"})
_ING_KEPT_AFTER = frozenset({"even", "cann", "inn", "earr", "herr", "out"})


def _region_after_vowel_consonant(word: str, start: int) -> int:
    """Return the offset after the first non-vowel that follows a vowel at or after start."""
    for index in range(start + 1, len(word)):
        if word[index] not in _VOWELS and word[index - 1] in _VOWELS:
            return index + 1
    return len(word)


def _ends_with_short_syllable(word: str) -> bool:
    if len(word) == 2:
        return word[0] in _VOWELS and word[1] not in _VOWELS
    return word.endswith("past") or (
        len(word) >= 3
        and word[-3] not in _VOWELS
        and word[-2] in _VOWELS
        and word[-1] not in _VOWELS
        and word[-1] not in "wxY"
    )


# Search scans every paragraph in the same order on each question, so an LRU cache
# smaller than the corpus vocabulary would miss on nearly every lookup. 2**18 entries
# cover the vocabulary of a maximum-size (16 MB) natural-language corpus; a full cache
# holds about 34 MiB.
@lru_cache(maxsize=262_144)
def fold_inflection(term: str) -> str:
    """Map a normalized English word to a key shared with its regular inflections.

    ``plan``, ``plans``, ``planned`` and ``planning`` share one key, as do
    ``verify``/``verifies``/``verified``. The key is a comparison value, not a word
    to display. Only lowercase ASCII words of three or more letters are folded;
    numbers, other scripts, Han characters and short words are returned unchanged.
    Irregular forms (``wrote``/``written``) and derivations are not merged here;
    owner records read ``IRREGULAR_FORMS`` for the former.
    """
    if not _FOLDABLE.fullmatch(term):
        return term
    if term in _EXCEPTIONAL_FORMS:
        return _EXCEPTIONAL_FORMS[term]

    # Prelude: an initial y, or a y after a vowel, is a consonant (marked Y).
    marked: list[str] = []
    for character in term:
        is_consonant_y = character == "y" and (not marked or marked[-1] in _VOWELS)
        marked.append("Y" if is_consonant_y else character)
    word = "".join(marked)
    r1 = next(
        (len(prefix) for prefix in _R1_PREFIXES if word.startswith(prefix)),
        _region_after_vowel_consonant(word, 0),
    )
    r2 = _region_after_vowel_consonant(word, r1)

    # Step 1a: plurals and third-person singular.
    if word.endswith("sses"):
        word = word[:-2]
    elif word.endswith(("ied", "ies")):
        word = word[:-3] + ("i" if len(word) > 4 else "ie")
    elif word.endswith(("us", "ss")):
        pass
    elif word.endswith("s") and any(character in _VOWELS for character in word[:-2]):
        word = word[:-1]

    # Step 1b: past tense and progressive forms.
    suffix = next(
        (end for end in ("eedly", "ingly", "edly", "eed", "ing", "ed") if word.endswith(end)),
        "",
    )
    stem = word[: -len(suffix)] if suffix else word
    if suffix in ("eed", "eedly"):
        if stem not in _EED_KEPT_AFTER and len(stem) >= r1:
            word = stem + "ee"
    elif suffix == "ing" and stem in _ING_KEPT_AFTER:
        pass
    elif suffix == "ing" and len(stem) == 2 and stem[1] == "y" and stem[0] not in _VOWELS:
        word = stem[0] + "ie"  # dying -> die, lying -> lie, tying -> tie
    elif suffix and any(character in _VOWELS for character in stem):
        word = stem
        if word.endswith(("at", "bl", "iz")):
            word += "e"
        elif word[-2:] in _DOUBLES:
            if not (len(word) == 3 and word[0] in "aeo"):  # add, egg and off keep both letters
                word = word[:-1]
        elif r1 == len(word) and _ends_with_short_syllable(word):
            word += "e"

    # Step 1c: a final y after a consonant that is not the first letter.
    if len(word) > 2 and word[-1] in "yY" and word[-2] not in _VOWELS:
        word = word[:-1] + "i"

    # Step 5: final -e and -ll, so "manage"/"managing" and "control"/"controlled" agree.
    if word.endswith("e"):
        index = len(word) - 1
        if index >= r2 or (index >= r1 and not _ends_with_short_syllable(word[:-1])):
            word = word[:-1]
    elif word.endswith("ll") and len(word) - 1 >= r2:
        word = word[:-1]

    return word.replace("Y", "y")


def match_terms(value: str) -> set[str]:
    """Return normalized terms with regular English inflections folded together."""
    return {fold_inflection(term) for term in normalized_tokens(value)}

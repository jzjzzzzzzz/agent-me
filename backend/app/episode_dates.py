"""Small, conservative day algebra. Anchor is a civil day, never a review timestamp."""

import re
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta

from .chat_recall import canonical_key

_DIGITS = str.maketrans("〇零一二三四五六七八九两", "001234567892")
MONTHS = (
    "january february march april may june july august september october november december".split()
)
WEEKDAYS = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
_MONTH = "|".join(f"{m}|{m[:3]}\\.?" for m in MONTHS)
_WEEKDAY = "|".join(w.lower() for w in WEEKDAYS)
_CN = r"[0-9一二两三四五六七八九〇零十]{1,4}"
_DAY = r"(\d{1,2})(?:th|st|rd|nd)?"
_SEP = r"[\s,.-]+"
UNITS = {
    "days": "d",
    "weeks": "w",
    "months": "m",
    "years": "y",
    "天": "d",
    "日": "d",
    "周": "w",
    "星期": "w",
    "个月": "m",
    "年": "y",
}
NUMBERS = "zero one two three four five six seven eight nine ten eleven twelve".split()


@dataclass(frozen=True)
class Day:
    present: bool
    value: date | None = None


def number(token: str) -> int:
    if token in {"a", "an"}:
        return 1
    if token in NUMBERS:
        return NUMBERS.index(token)
    token = token.translate(_DIGITS)
    if "十" in token:
        left, right = token.split("十")
        if len(left) > 1 or len(right) > 1:
            raise ValueError("invalid tens")
        return int(left or 1) * 10 + int(right or 0)
    return int(token)


def shift(anchor: date, n: int, unit: str) -> date:
    if unit in ("d", "w"):
        return anchor + timedelta(days=n * (7 if unit == "w" else 1))
    year, m = divmod(anchor.year * 12 + anchor.month - 1 + n * (12 if unit == "y" else 1), 12)
    return date(year, m + 1, min(anchor.day, monthrange(year, m + 1)[1]))


def _dates(q, anchor):
    for y, m, d in re.findall(r"(?<!\d)(\d{4})[./-](\d{1,2})[./-](\d{1,2})(?!\d)", q):
        yield date(int(y), int(m), int(d))
    for m, d, y in re.findall(r"(?<!\d)(\d{1,2})[./-](\d{1,2})[./-](\d{4})(?!\d)", q):
        if int(m) > 12:
            m, d = d, m
        elif int(d) <= 12 and m != d:
            raise ValueError("ambiguous date order")
        yield date(int(y), int(m), int(d))
    for y, m, d in re.findall(
        rf"([0-9〇零一二三四五六七八九]{{4}}年|去年|今年|明年)\s*({_CN})月\s*({_CN})[日号]?", q
    ):
        # Do not split an unqualified month into a short year and a second month.
        if len(y) == 2:
            year = anchor.year + {"去年": -1, "今年": 0, "明年": 1}[y]
        else:
            year = number(y[:-1])
        yield date(year, number(m), number(d))
    for pat, order in (
        (rf"\b({_MONTH}){_SEP}(?:the )?{_DAY}{_SEP}(\d{{4}})\b", (2, 0, 1)),
        (rf"\b{_DAY}{_SEP}(?:of )?({_MONTH}){_SEP}(\d{{4}})\b", (2, 1, 0)),
        (rf"\b(\d{{4}}){_SEP}({_MONTH}){_SEP}{_DAY}\b", (0, 1, 2)),
    ):
        for match in re.findall(pat, q):
            year, month, day = (match[j] for j in order)
            yield date(
                int(year), next(i for i, m in enumerate(MONTHS, 1) if m[:3] == month[:3]), int(day)
            )

    days = {
        "day before yesterday": -2,
        "day after tomorrow": 2,
        "yesterday": -1,
        "today": 0,
        "tomorrow": 1,
        "大前天": -3,
        "前天": -2,
        "昨天": -1,
        "昨日": -1,
        "今天": 0,
        "今日": 0,
        "明天": 1,
        "明日": 1,
        "大后天": 3,
        "后天": 2,
    }
    for name in re.findall("|".join(rf"\b{k}\b" if k.isascii() else k for k in days), q):
        yield shift(anchor, days[name], "d")
    for mod, weekday in re.findall(rf"\b(last|this|next|previous|coming)\s+({_WEEKDAY})\b", q):
        wd = WEEKDAYS.index(weekday.title())
        delta = wd - anchor.weekday()
        if mod in ("last", "previous"):
            delta = delta % 7 - 7
        elif mod == "coming":
            delta = delta % 7 or 7
        elif mod == "next":
            delta += 7
        yield shift(anchor, delta, "d")
    for mod, weekday in re.findall(
        r"(上上|下下|上|这|本|下)(?:个)?(?:星期|周|礼拜)([一二三四五六日天])", q
    ):
        delta = {"上上": -2, "上": -1, "这": 0, "本": 0, "下": 1, "下下": 2}[mod]
        wd = "一二三四五六日".index(weekday.replace("天", "日"))
        yield shift(anchor, delta * 7 + wd - anchor.weekday(), "d")
    for count, unit, sign in re.findall(rf"({_CN})\s*(天|日|周|星期|个月|年)(?:以|之)?(前|后)", q):
        yield shift(anchor, number(count) * (-1 if sign == "前" else 1), UNITS[unit])
    nums = "|".join(NUMBERS)
    for pre, count, unit, post in re.findall(
        rf"\b(in\s+)?(\d{{1,4}}|a|an|{nums})\s+(day|week|month|year)s?\b"
        r"(?:\s+(ago|from now|later)\b)?",
        q,
    ):
        if pre or post:
            sign = -1 if post in ("ago", "before today") else 1
            yield shift(anchor, sign * number(count), UNITS[unit + "s"])


def read_day(text: str, anchor: date) -> Day:
    q = canonical_key(text)
    q = re.sub(r"\s+", " ", q).replace("sept.", "sep.")
    q = re.sub(
        r"(?<=\w) (after|before|from) today\b",
        lambda m: " ago" if m[1] == "before" else " from now",
        q,
    )
    try:
        options = set(_dates(q, anchor))
    except (ValueError, OverflowError):
        return Day(True)
    if len(options) == 1:
        return Day(True, options.pop())
    # Underspecified dates must not turn into a lookup at a remembered anchor.
    missing = bool(re.search(r"\d{1,2}月|\d{1,2}/\d{1,2}|(?<!\d)\d{4}[-.]\d", q))
    return Day(bool(options) or missing)


def resolve_day(text: str, anchor: date) -> date | None:
    return read_day(text, anchor).value

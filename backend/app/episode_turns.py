"""Ground relative episode questions in a live, topic-local time series.

A bookmark names a position; it never contains an answer. All positions are
revalidated against the already filtered snapshot. Comparing two entries is a
read, not navigation: an endpoint mentioned as a comparator cannot steal focus.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, replace
from datetime import UTC, date
from typing import TYPE_CHECKING, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field

from .chat_recall import canonical_key
from .episode_compass import project
from .episode_dates import NUMBERS, WEEKDAYS, Day, number, read_day
from .history import Contract
from .memory import MemoryInputError
from .temporal_metric import Program, predict

if TYPE_CHECKING:
    from .twin_atlas import AtlasRequest, Source


class Bookmark(Contract):
    parked: bool = Field(False, strict=True)
    topic: str = Field(pattern=r"^[\w-]{2,40}$")
    path: str = Field(pattern=r"^memory/[\w-]{1,80}@[0-9]{1,12}$")
    version: str = Field(pattern="^[0-9a-f]{64}$")


class Resolution(Contract):
    kind: Literal["entry", "gap", "weekday", "missing", "clarify", "stale"]
    number: int | None = None
    learned: Literal["entry", "weekday", "gap"] | None = None
    displacement: int | None = None
    axis: Literal["earlier", "later", "resume", "date", "weekday"] | None = None
    margin: float | None = None


@dataclass(frozen=True)
class Result:
    resolution: Resolution
    answer: str
    rows: list[Source]
    trail: tuple[Bookmark, ...]


@dataclass(frozen=True)
class Move:
    day: Day
    rank: int | None
    delta: int | None
    gap: bool
    weekday: bool
    resume: bool
    ambiguous: bool
    learned: Program | None = None

    @property
    def active(self):
        return (
            self.day.present
            or self.rank is not None
            or self.delta is not None
            or self.gap
            or self.weekday
            or self.resume
            or self.ambiguous
        )


_CHINESE = r"[零一二三四五六七八九十两\d]{1,3}"
_ORDINAL = "first second third fourth fifth sixth seventh eighth ninth tenth".split()
_COUNT = "|".join(NUMBERS[1:])
_RANK = "|".join(_ORDINAL)
_NOUN = (
    r"(?:entries|events?|records?|ones?|times?|steps?|spots?|places?|sessions?|positions?|notes?)"
)
_RELATIVE = r"(?:forward(?:s)?|ahead|after|back(?:ward)?s?|before|earlier|later)"


def ranks(q: str):
    for reverse, n in re.findall(rf"(倒数|倒数的)?第\s*({_CHINESE})", q):
        yield number(n) * (-1 if reverse else 1)
    ordinal = rf"\b({_RANK}|\d{{1,3}}(?:st|nd|rd|th))\b"
    tail = r"[- ]+(?:to[- ]+)?(?:the )?(last|latest|most recent|newest)\b"
    for word, reverse in re.findall(ordinal + "(?:" + tail + ")?", q):
        n = int(word[:-2]) if word[0].isdigit() else _ORDINAL.index(word) + 1
        yield n * (-1 if reverse else 1)
    if re.search(r"最早|头一|首次|最初|\b(?:oldest|earliest|initial)\b", q):
        yield 1
    # In "second to last" both words name the same position.
    rest = re.sub(ordinal + tail, "", q)
    if re.search(r"最近|最新|最后|末次|\b(?:latest|last|newest|most recent)\b", rest):
        yield -1
    if re.search(r"\bpenultimate\b|倒二", q):
        yield -2


def offsets(q: str):
    for sign, n in re.findall(
        rf"(?:往|向|朝)(前|后)(?:面)?(?:再)?(?:数|翻|推|看|移|跳|走|找|挪|算)?\s*({_CHINESE})", q
    ):
        yield number(n) * (1 if sign == "后" else -1)
    for sign in re.findall(
        r"(上上|下下|上|下)(?:面)?(?:一|一小)?(?:个|次|回|条|篇|项|场|份|则|段|笔|张|轮|页|记录)", q
    ):
        yield len(sign) if sign.startswith("下") else -len(sign)
    for sign in re.findall(
        r"(?<!最)(前|后)(?:面|边|头|方)?(?:的)?(?:那|这)?(?:一|个)(?:个|次|回|条|篇|项|场|则|笔|段|张|页)",
        q,
    ):
        yield 1 if sign == "后" else -1
    for sign in re.findall(r"(之[前后]|[前后]面)的?那(?:个|篇|条|次)", q):
        yield 1 if "后" in sign else -1
    for sign in re.findall(r"\b(next|previous|following|preceding|prior)\b", q):
        yield 1 if sign in {"next", "following"} else -1
    for n, direction in re.findall(rf"\b({_COUNT}|\d{{1,3}})\s+(?:{_NOUN}\s+)?({_RELATIVE})\b", q):
        yield number(n) * (1 if direction.startswith(("for", "ahead", "after", "later")) else -1)
    for direction, n in re.findall(
        rf"\b({_RELATIVE})\s+(?:by\s+)?({_COUNT}|\d{{1,3}})\b(?!\s+(?:days?|weeks?|months?|years?))",
        q,
    ):
        yield number(n) * (1 if direction.startswith(("for", "ahead", "after", "later")) else -1)
    for sign in re.findall(r"\b(earlier|later)\s+(?:one|entry|record)\b", q):
        yield 1 if sign == "later" else -1
    for sign in re.findall(r"\b(before|after)\s+(?:that|this|it|there|the current)\b", q):
        yield 1 if sign == "after" else -1


def parse(q: str, today: date, *, manifold=False, flat=False, named=False) -> Move:
    # A restatement replaces the rejected selector, not the original topic.
    q = re.sub(
        r"^(?:不是|不要|我说的不是|not\b)[^,，;；]{1,60}[,，;；]\s*(?:而?是|but\b)?", "", q.strip()
    )
    day = read_day(q, today)
    # Calendar ordinals like March 3rd are not positions in the archive.
    text = re.sub(r"\b\d{1,2}(?:st|nd|rd|th)\b", "", q) if day.present else q
    gap = bool(
        re.search(
            r"相隔|隔了?|间隔|几天|多少天|差了?几天|相差|时隔|"
            r"\b(?:gap|how many days|how long|days apart|days between|days elapsed)\b",
            q,
        )
    )
    weekday = bool(
        re.search(r"星期几|周几|礼拜几|\b(?:weekday|day of (?:the )?week|day of week)\b", q)
    )
    resume = bool(
        re.search(
            r"几号|哪一天|哪天|什么日期|日期是|几月几|"
            r"\b(?:what date|which date|when was that|day of the month|the date of)\b|"
            r"回到|说回|回头|回去|刚才|刚刚|之前说|接着聊|上面提|那一?条呢|那天呢|那次呢|刚提到|聊的|"
            r"\b(?:back to|return to|revisit|resume|talking about|discussed|mentioned|"
            r"that (?:one|entry|day)|where we left off|back on)\b",
            q,
        )
    )
    # Weekday modifiers aren't navigation ("next Monday" != next episode).
    text = re.sub(
        r"\b(?:next|previous|last)\s+(?:mon|tues|wednes|thurs|fri|satur|sun)day\b", "", text
    )
    try:
        order = set(ranks(text))
        steps = set(offsets(text))
    except ValueError:
        return Move(day, None, None, gap, weekday, resume, True)
    learned = None
    # Do not reinterpret hard ranks, dates, multi-step conflicts or existing steps.
    # Learn an operator on utterance text alone; memory paths are never features.
    # A named topic return is not a step into that topic's past.
    fixed_return = named and resume and not (weekday or gap)
    if manifold and not (
        fixed_return or day.present or order or len(steps) > 1 or (gap and weekday)
    ):
        candidate = predict(q, flat=flat, observed="weekday" if weekday else "gap" if gap else None)
        if candidate and (not steps or candidate.step in steps):
            changed = False
            if candidate.step and not steps:
                steps.add(candidate.step)
                changed = True
            if not (gap or weekday):
                if candidate.op == "gap" and steps:
                    gap = changed = True
                elif candidate.op == "weekday":
                    weekday = changed = True
                elif candidate.op == "entry" and named and not steps and not resume:
                    resume = changed = True
            if changed:
                learned = candidate
    conflict = (
        len(steps) > 1
        or len(order) > 1
        or 0 in (steps | order)
        or (day.present and day.value is None)
        or (gap and (weekday or not steps))
        or bool(
            re.search(r"不要|不是|别选|除了|跳过|跳过了|\b(?:not|except|skip|excluding|don't)\b", q)
        )
        or bool(
            re.search(
                r"\b(?:next|previous|last)\s+(?:day|week|month|year)\b|上周|下周",
                q,
            )
        )
        and not day.present
    )
    return Move(
        day,
        next(iter(order), None),
        next(iter(steps), None),
        gap,
        weekday,
        resume,
        conflict,
        learned,
    )


def zone(name: str):
    if name == "UTC":
        return UTC
    try:
        return ZoneInfo(name)
    except (ValueError, ZoneInfoNotFoundError) as exc:
        raise MemoryInputError("Unknown calendar zone; try UTC") from exc


def series(rows, topic):
    return sorted((r for r in rows if r.occurred and topic in r.tags), key=lambda r: r.occurred)


def fingerprint(payload, items):
    scope = [payload.project_id, payload.calendar_zone, str(payload.as_of), str(payload.known_at)]
    return hashlib.sha256(json.dumps([scope, [r.path for r in items]]).encode()).hexdigest()


def validated(payload, rows):
    live = {}
    for mark in payload.trail:
        items = series(rows, mark.topic)
        if mark.version == fingerprint(payload, items) and any(r.path == mark.path for r in items):
            live[mark.topic] = mark
    return live


def parked(payload, rows):
    """An aside cuts implicit reference; a named return is still possible."""
    if not payload.question or payload.follow:
        return ()
    return tuple(m.model_copy(update={"parked": True}) for m in validated(payload, rows).values())


def locate(
    payload: AtlasRequest, rows: list[Source], when, *, flat_ablation=False
) -> Result | None:
    """Join selectors by intersection; never break a temporal tie by storage order."""
    if not payload.question or payload.follow:
        return None
    clock = zone(payload.calendar_zone)
    q = canonical_key(payload.question)
    visible = [r for r in rows if r.occurred and r.tags]
    # Don't turn a simple topic search into a temporal question.
    tags = {tag for r in visible for tag in r.tags if tag in q}

    def mentions(t):
        if t.isascii():
            return bool(re.search(r"(?<![a-z0-9_-])" + re.escape(t) + r"(?![a-z0-9_-])", q))
        return t in q

    named = {t for t in tags if mentions(t)}
    named = {t for t in named if not any(t != s and t in s for s in named)}
    # Remove topic text so that e.g. #Next and #Yesterday do not become operators.
    text = q
    for t in sorted(named, key=len, reverse=True):
        text = text.replace("#" + t, " ").replace(t, " ")
    try:
        move = parse(
            text,
            when.astimezone(clock).date(),
            manifold=bool(payload.manifold and payload.trail),
            flat=flat_ablation,
            named=bool(named),
        )
    except OverflowError as exc:
        raise MemoryInputError("Date outside calendar zone") from exc
    projection = None
    if (
        payload.compass
        and not move.learned
        and payload.trail
        and not (
            move.ambiguous
            or move.day.present
            or move.rank
            or move.delta
            or move.gap
            or move.weekday
        )
    ):
        proposed = project(text, named=bool(named))
        # Only fill empty slots. A specialisation of "what day" to weekday
        # is possible, but never replace an explicit step, rank or clock.
        if proposed and (not move.resume or proposed.action == "weekday"):
            projection = proposed
            move = replace(
                move,
                delta={"earlier": -1, "later": 1}.get(proposed.action),
                resume=proposed.action in ("resume", "date"),
                weekday=proposed.action == "weekday",
            )
    if not move.active or not (named or payload.trail or "#" in q):
        return None
    zh = payload.language == "zh"

    live = validated(payload, visible)

    if payload.trail and payload.trail[0].topic not in live:
        live = {t: m.model_copy(update={"parked": True}) for t, m in live.items()}

    def reject(kind="clarify"):
        messages = {
            "clarify": (
                "请给出一个标签和明确的日期或次序。",
                "Specify one topic and an unambiguous date or position.",
            ),
            "missing": (
                "这个范围内没有符合条件的已确认经历。",
                "No reviewed occurrence matches in this scope.",
            ),
            "stale": (
                "时间线已变化，请重新选择经历。",
                "The timeline changed. Select the entry again.",
            ),
        }
        # A failed step is not a move. Keep only revalidated, in-scope bookmarks.
        kept = tuple(live.values()) if kind != "stale" else ()
        return Result(Resolution(kind=kind), messages[kind][0 if zh else 1], [], kept)

    if len(named) > 1 or "#" in text:
        live = {t: m.model_copy(update={"parked": True}) for t, m in live.items()}
        return reject()
    if move.ambiguous:
        return reject()
    topic = next(iter(named)) if named else payload.trail[0].topic

    if not named and payload.trail[0].parked:
        return reject("clarify" if topic in live else "stale")
    items = series(visible, topic)
    if not items:
        return reject("stale")
    current = live.get(topic)
    here = next((i for i, r in enumerate(items) if current and r.path == current.path), None)
    try:
        days = [r.occurred.astimezone(clock).date() for r in items]
    except OverflowError as exc:
        raise MemoryInputError("Occurrence outside calendar zone") from exc
    # Relative civil offsets from the current occurrence are not ordinal steps.
    # "two days ago" uses the query clock; "two days later" uses the bookmark.
    if re.search(
        r"\b(?:days?|weeks?|months?|years?) later\b|"
        r"(?:那天|当时|那次)(?:起|再)?[零一二三四五六七八九十两\d]+(?:天|周|个月|年)后",
        text,
    ):
        if here is None:
            return reject()
        move = parse(text, days[here])
        if move.ambiguous or not move.day.value:
            return reject()
    selections = []
    if move.day.value:
        selections.append({i for i, d in enumerate(days) if d == move.day.value})
    if move.rank:
        selections.append({move.rank - 1 if move.rank > 0 else len(items) + move.rank})
    needs_anchor = (move.delta and not move.gap) or not selections
    if needs_anchor and here is None:
        return reject("stale" if any(m.topic == topic for m in payload.trail) else "clarify")
    if move.delta and not move.gap:
        selections.append({here + move.delta})
    if not selections:
        selections.append({here})
    options = set.intersection(*selections)
    if len(options) > 1 or (not options and len(selections) > 1):
        return reject()
    if not options:
        return reject("missing")
    idx = options.pop()
    watch = [idx, idx + move.delta] if move.gap else [idx]
    for i in watch:
        if not 0 <= i < len(items):
            return reject("missing")
        if any(j != i and r.occurred == items[i].occurred for j, r in enumerate(items)):
            return reject()
    anchor = items[idx]
    position = Bookmark(topic=topic, path=anchor.path, version=fingerprint(payload, items))
    trail = (position, *(m for t, m in live.items() if t != topic))[:4]
    label = days[idx].isoformat()
    if move.gap:
        other = days[watch[1]]
        n = abs((days[idx] - other).days)
        answer = (
            f"{label} 与 {other} 相隔 {n} 个日历日。"
            if zh
            else f"{label} and {other} are {n} calendar days apart."
        )
        result = Resolution(kind="gap", number=n)
    elif move.weekday:
        n = days[idx].isoweekday()
        answer = (
            f"{label} · 星期{'一二三四五六日'[n - 1]}" if zh else f"{label} · {WEEKDAYS[n - 1]}"
        )
        result = Resolution(kind="weekday", number=n)
    else:
        answer = label
        result = Resolution(kind="entry")
    if move.learned:
        result = result.model_copy(
            update={
                "learned": move.learned.op,
                "displacement": move.delta or 0,
                "margin": move.learned.margin,
            }
        )
    if projection:
        result = result.model_copy(update={"axis": projection.action, "margin": projection.margin})
    return Result(result, answer, [items[i] for i in watch], trail)

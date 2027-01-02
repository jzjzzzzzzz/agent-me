"""Sparse contrast axes for incomplete episode queries; no corpus or model calls.

Subtract before normalizing: common features of the two sides cancel exactly.
The margin measures alignment, not probability. No user vectors are cached.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from .chat_recall import canonical_key

# Same carrier on both sides. None is a veto, never an executable operation.
_PAIRS = (
    (
        "earlier",
        "later",
        (
            ("show the earlier entry", "show the later entry"),
            ("the earlier record please", "the later record please"),
            ("the one just before", "the one just after"),
            ("go one backward", "go one forward"),
            ("move one step back", "move one step ahead"),
            ("scroll backwards", "scroll forwards"),
            ("the older neighboring note", "the newer neighboring note"),
            ("the preceding item", "the succeeding item"),
            ("the prior page", "the following page"),
            ("the one that came before", "the one that came next"),
            ("roll back one", "advance one"),
            ("再往前一点", "再往后一点"),
            ("给我看看更早的记录", "给我看看更晚的记录"),
            ("较早的那份", "较晚的那份"),
            ("早一点的", "晚一点的"),
            ("前边那条记录", "后边那条记录"),
            ("紧挨着前面的", "紧挨着后面的"),
            ("能翻到上一页吗", "能翻到下一页吗"),
            ("退一格", "进一格"),
            ("前一笔", "后一笔"),
            ("接在它之前的", "接在它之后的"),
        ),
    ),
    (
        "weekday",
        "date",
        (
            ("which day in the week", "which day in the month"),
            ("day of week", "day of month"),
            ("what weekday did it land on", "what date did it land on"),
            ("一周里的哪天", "一个月里的哪天"),
            ("礼拜几呀", "几月几日呀"),
            ("当天周几", "当天几号"),
        ),
    ),
    (
        "resume",
        None,
        (
            ("let's continue our earlier topic", "let's change our earlier topic"),
            ("pick up our discussion", "drop our discussion"),
            ("returning to that note", "ignoring that note"),
            ("where did we leave off", "where did we meet"),
            ("继续刚刚的话题", "换掉刚刚的话题"),
            ("接着刚才那一笔", "不管刚才那一笔"),
            ("我们再聊聊", "我们不聊了"),
            ("重新谈谈那个", "不再提那个"),
        ),
    ),
)


def features(text: str) -> dict[str, float]:
    # Local word geometry in English; avoid requiring a Chinese segmenter.
    # Entry/record/note are interchangeable carriers, not directions.
    text = re.sub(r"\b(?:entry|item|record|note|page|episode)\b", "entry", text)
    result = {}
    for part in re.findall(r"[a-z]+(?: [a-z]+)*|[\u3400-\u9fff]+", canonical_key(text)):
        han = not part.isascii()
        tokens = list(part) if han else part.split()
        for width, weight in enumerate((0.45, 1.0, 0.65) if han else (1.0, 0.6), 1):
            for i in range(len(tokens) - width + 1):
                result[
                    "".join(tokens[i : i + width]) if han else " ".join(tokens[i : i + width])
                ] = weight
    return result


def unit(v):
    length = math.sqrt(sum(w * w for w in v.values()))
    return {k: w / length for k, w in v.items() if w}


def dot(large, small):
    return sum(large.get(k, 0.0) * v for k, v in small.items())


def axes():
    for negative, positive, pairs in _PAIRS:
        for left, right in pairs:
            a, b = features(left), features(right)
            delta = unit({k: b.get(k, 0.0) - a.get(k, 0.0) for k in sorted(a.keys() | b.keys())})
            yield negative, positive, unit(a), unit(b), delta


_AXES = tuple(axes())
_SPAN = frozenset(k for _, _, a, b, _ in _AXES for k in a.keys() | b.keys())


@dataclass(frozen=True)
class Projection:
    action: str
    margin: float


def project(text: str, *, named: bool) -> Projection | None:
    # Don't invent a topic, amount, correction, calendar operation or interval.
    text = canonical_key(text)
    if len(text) > 160 or re.search(
        r"[#\d二三四五六七八九十两年月秒时]|相隔|间隔|多久|几天|不要|不是|还是|或者|别|不想|"
        r"\b(?:not|nor|or|but|except|instead|two|three|four|five|more|less|never|"
        r"six|seven|eight|nine|ten|eleven|twelve|days|ago|hours?|minutes?|years?|months|until|since|gap|between)\b",
        text,
    ):
        return None
    # Orthogonally drop unseen coordinates, but require actual carrier overlap
    # in the original space. A single direction word is not sufficient.
    raw = unit(features(text))
    q = unit({k: w for k, w in raw.items() if k in _SPAN})
    scores = {}
    for left, right, a, b, direction in _AXES:
        signed = dot(q, direction)
        if not signed:
            continue
        label, side = (right, b) if signed > 0 else (left, a)
        # A bare Chinese character (e.g. 下 in 下雨) cannot license a movement.
        if not any(k in q and k in direction and len(k) > 1 for k in side):
            continue
        affinity = dot(q, side)
        if dot(raw, side) < 0.22 or affinity < 0.32:
            continue
        if (
            label in ("earlier", "later")
            and not any(k in raw and len(k) > 1 and k not in direction for k in side)
            and not any(k in raw and (len(k) > 1 and not k.isascii() or " " in k) for k in side)
        ):
            continue
        scores[label] = max(scores.get(label, 0.0), abs(signed) * math.sqrt(affinity))
    if not scores:
        return None
    best = max(scores, key=scores.get)
    top = scores.pop(best)
    margin = top - max(scores.values(), default=0.0)
    if best is None or top < 0.20 or margin < 0.12:
        return None
    if best in {"earlier", "later"} and ({"earlier", "later"} & scores.keys()):
        return None
    if (
        best in {"earlier", "later"}
        and text.isascii()
        and not (raw.keys() & {"entry", "one", "step", "scroll", "position", "place", "spot"})
    ):
        return None
    if best == "resume" and not named:
        return None
    return Projection(best, round(margin, 4))

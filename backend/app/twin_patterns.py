"""Mine within-owner contrasts, not instructions or blanket preferences.

One trial is a dated choice, not one retrieved chunk. We compare only the same
question and menu. The predicate learner never sees the rationale or outcome:
both are post-choice and are shown only as evidence, not as predictive inputs.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from pydantic import Field, ValidationError, field_validator

from .chat_recall import canonical_key
from .decisions import PREFIX, Option, Recorded
from .history import Contract
from .memory import MemoryConflict, MemoryInputError
from .memory_models import valid_unicode
from .memory_time import TimeRangeError, utc
from .twin_journal import CHOICE, parse_choice


class Follow(Contract):
    topic: str = Field(pattern="^[0-9a-f]{64}$")
    # Version of the evidence, not an authority to recover any old record.
    version: str = Field(pattern="^[0-9a-f]{64}$")
    replies: tuple[Option, ...] = Field(default=(), max_length=2)

    @field_validator("replies")
    @classmethod
    def check_text(cls, replies):
        return tuple(valid_unicode(v) for v in replies)


class Witness(Contract):
    path: str
    at: datetime
    choice: str
    reasons: str
    conditions: list[str]
    outcome: str | None
    feedback: str | None


class Branch(Contract):
    value: str
    winner: str
    support: int
    total: int


class Replay(Contract):
    considered: int = 0
    comparable: int = 0
    direct: int = 0
    conditional: int = 0
    questions: int = 0
    missing: int = 0
    fixed: int = 0
    harmed: int = 0


class Rule(Contract):
    replay: Replay
    focus: Follow
    context: str
    alternatives: list[str]
    given: list[str]
    counts: dict[str, int]
    winner: str | None
    status: Literal["contrast", "tie", "example", "pattern"]
    pivot: str | None
    branches: list[Branch]
    advantage: int
    evidence: list[Witness]
    total: int
    conflicts: int


@dataclass(frozen=True)
class Trial:
    witness: Witness
    features: dict[str, str]
    known: datetime
    menu: tuple[str, ...]
    context: str
    active_from: datetime | None = None


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False).encode()).hexdigest()


def features(constraints):
    result = {}
    # Only stated values are observations. An absent tag isn't a negative.
    for s in constraints:
        k, sep, v = s.replace("＝", "=").partition("=")
        if not sep and len(constraints) == 1:
            k, v = "", s
        elif not sep or not k.strip():
            continue
        result.setdefault(k.strip(), set()).add(v.strip())
    return {k: next(iter(v)) for k, v in result.items() if len(v) == 1 and "" not in v}


def read_trial(r, project, known):
    if r["entity_id"] != project or r["kind"] != "decision":
        return None
    journal = r["key"] == CHOICE
    try:
        if journal:
            d = parse_choice(r["content"], r["occurred_at"], project)
        elif r["key"].startswith(PREFIX) and r["source"] == "manual":
            d = Recorded.model_validate_json(r["content"])
        else:
            return None
        occurred, outcome_at = utc(d.timestamp), utc(d.feedback_at)
        # JSON escapes in a manually edited record are not validated by Entry.
        valid_unicode(d.model_dump_json())
    except (ValidationError, ValueError, TimeRangeError):
        return None
    if (
        d.project_id != project
        or d.sensitivity == "sensitive"
        or (not journal and d.confidence != r["confidence"])
        or occurred != utc(r["occurred_at"])
        or occurred > known
    ):
        return None
    feedback = outcome_at is not None and occurred <= outcome_at <= known
    witness = Witness(
        path=f"memory/{r['id']}@{r['revision']}",
        at=occurred,
        choice=d.selected,
        reasons=d.rationale,
        conditions=d.constraints,
        outcome=d.outcome if feedback else None,
        feedback=d.feedback if feedback else None,
    )
    return Trial(
        witness,
        features(d.constraints),
        utc(r["updated_at"]),
        tuple(sorted(d.alternatives)),
        d.context,
        utc(r["valid_from"]),
    )


def winner(counts):
    top = counts.most_common(2)
    if top and (len(top) == 1 or top[0][1] > top[1][1]):
        return top[0][0]
    return None


def held_out(counts):
    """Number right after holding out each observation; tied votes get no credit."""
    best = winner(counts)
    if best is None:
        return 0
    others = max((n for x, n in counts.items() if x != best), default=0)
    return counts[best] if counts[best] - 1 > others else 0


def votes(rows):
    return Counter(t.witness.choice for t in rows)


def split(rows, used):
    """Ask only for a change of winner that survives losing one supporting vote.

    Evaluate each split against *the same rows*. Unlabelled cases give
    neither side credit. Penalize fragmentation by one extra hit per extra branch.
    """
    if len(rows) < 4:
        return None
    options = defaultdict(lambda: defaultdict(list))
    for t in rows:
        for k, v in t.features.items():
            if k not in used:
                options[k][v].append(t)
    best = None
    for key, groups in sorted(options.items()):
        if not 2 <= len(groups) <= 5:
            continue
        branches = []
        saved = 0
        covered_votes = Counter()
        for value, subset in sorted(groups.items()):
            c = votes(subset)
            hits = held_out(c)
            if not hits:
                break
            branches.append(Branch(value=value, winner=winner(c), support=hits, total=len(subset)))
            saved += hits
            covered_votes.update(c)
        if len(groups) != len(branches) or len({b.winner for b in branches}) < 2:
            continue
        covered = sum(b.total for b in branches)
        # A strong baseline: even allow the constant choice to see all the labels.
        saved -= max(covered_votes.values())
        score = (saved - (len(groups) - 1), covered)
        if covered * 3 < len(rows) * 2 or score[0] <= 0:
            continue
        if best is None or score > best[0]:
            best = score, key, groups, branches, saved
    return best


def unique(rows):
    by_time = defaultdict(list)
    for t in rows:
        by_time[t.witness.at].append(t)
    good = []
    for _, items in sorted(by_time.items(), reverse=True):
        if len({(t.witness.choice, tuple(sorted(t.witness.conditions))) for t in items}) == 1:
            good.append(max(items, key=lambda t: (t.known, t.witness.path)))
    return good, len(by_time) - len(good)


def replay(rows):
    """Walk forward over surviving revisions. Reveal only the requested feature.

    Bulk imports arrive late: never count an event as evidence before its review.
    This is a retrospective diagnostic, not a reconstruction of deleted history.
    """
    result = Counter()
    for target in rows[:30]:
        result["considered"] += 1
        training = [
            r
            for r in rows
            if max(r.witness.at, r.known, r.active_from or r.known) < target.witness.at
        ]
        if len(training) < 2:
            continue
        result["comparable"] += 1
        answer = target.witness.choice
        base = winner(votes(training)) == answer
        used = set()
        for _ in range(2):
            pivot = split(training, used)
            if not pivot:
                break
            _, k, groups, _, _ = pivot
            result["questions"] += 1
            answer_value = target.features.get(k)
            if answer_value not in groups:
                result["missing"] += 1
                break
            used.add(k)
            training = groups[answer_value]
        hit = winner(votes(training)) == answer
        result["direct"] += base
        result["conditional"] += hit
        result["fixed"] += hit and not base
        result["harmed"] += base and not hit
    return Replay(**result)


def stated(question, context, pivot):
    """Only inherit an unambiguous, whole affirmative condition; never a substring."""
    _, name, options, _, _ = pivot
    raw = canonical_key(question).strip(" .?!。！？")
    if not raw.startswith(canonical_key(context)):
        return None
    raw = raw[len(canonical_key(context)) :].strip(" ,，:：")
    key = re.escape(canonical_key(name))
    hits = []
    for value in options:
        arg = re.escape(canonical_key(value))
        prefix = rf"(?:{key}\s*(?:=|是|在|is )\s*)?" if key else ""
        if re.fullmatch(
            r"(?:那|这次|如果|那如果|what if |if )?" + prefix + arg + r"(?:呢|的话呢)?", raw
        ):
            hits.append(value)
    return hits[0] if len(hits) == 1 else None


def describe(topic, items, focus, question=""):
    rows, conflicts = unique(items)
    check = replay(rows)
    sample = items[0]
    version = digest(sorted(t.witness.path for t in items))
    if focus and focus.version != version:
        raise MemoryConflict("Choices have changed; reopen this pattern")
    follow = focus or Follow(topic=topic, version=version)
    if not focus and question and (first := split(rows, set())):
        value = stated(question, sample.context, first)
        if value is not None:
            follow = follow.model_copy(update={"replies": (value,)})
    given = {}
    for answer in follow.replies:
        pivot = split(rows, given)
        if pivot is None or answer not in pivot[2]:
            raise MemoryInputError("Choose a displayed answer to the current question")
        _, key, groups, _, _ = pivot
        given[key] = answer
        rows = groups[answer]
    pivot = split(rows, given) if len(given) < 2 else None
    counts = votes(rows)
    top = winner(counts)
    status = (
        "contrast"
        if pivot
        else ("tie" if top is None else "example" if not held_out(counts) else "pattern")
    )
    # Show supporting and opposing observations, even if the majority is very recent.
    examples = []
    for choice in sample.menu:
        matches = [t for t in rows if t.witness.choice == choice]
        if matches:
            examples.append(matches[0].witness)
    if len(examples) < 6:
        examples.extend(
            [t.witness for t in rows[:12] if t.witness not in examples][: 6 - len(examples)]
        )
    return Rule(
        replay=check,
        focus=follow,
        context=sample.context,
        alternatives=list(sample.menu),
        given=[f"{k}={v}" if k else v for k, v in given.items()],
        counts=dict(counts),
        winner=top,
        status=status,
        pivot=pivot[1] if pivot else None,
        branches=pivot[3] if pivot else [],
        advantage=pivot[4] if pivot else 0,
        evidence=sorted(examples, key=lambda t: t.at, reverse=True),
        total=len(rows),
        conflicts=conflicts,
    )


def patterns(trials, focus=None, question=""):
    groups = defaultdict(list)
    for t in trials:
        groups[(t.context, t.menu)].append(t)
    if focus:
        for key, items in groups.items():
            if digest(key) == focus.topic:
                return [describe(focus.topic, items, focus)]
        raise MemoryConflict("This topic is no longer available")
    # Search within the allowed set. Never expand scope using a supplied topic.
    ranked = sorted(
        groups,
        key=lambda key: (
            canonical_key(key[0]) in canonical_key(question),
            len(groups[key]),
            max(t.witness.at for t in groups[key]),
        ),
        reverse=True,
    )
    return [
        describe(digest(key), groups[key], None, question)
        for key in ranked[:6]
        if (not question and len(groups[key]) > 1)
        or canonical_key(key[0]) in canonical_key(question)
    ]

"""A pure preflight gate. No Store, filesystem, transport or retrieval dependency."""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .memory_models import valid_unicode


class HistoryDecision(StrEnum):
    NO_HISTORY = "NO_HISTORY"
    SESSION_ONLY = "SESSION_ONLY"
    RETRIEVE_PROFILE = "RETRIEVE_PROFILE"
    RETRIEVE_EPISODIC = "RETRIEVE_EPISODIC"
    RETRIEVE_PROJECT = "RETRIEVE_PROJECT"
    RETRIEVE_DECISIONS = "RETRIEVE_DECISIONS"
    RETRIEVE_MULTIPLE = "RETRIEVE_MULTIPLE"
    ASK_CLARIFICATION = "ASK_CLARIFICATION"


Category = Literal["profile", "episodic", "project", "decisions"]
ALL: tuple[Category, ...] = ("profile", "episodic", "project", "decisions")


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class HistoryRequest(Contract):
    policy: Literal["never", "always", "existing", "adaptive", "learned", "model"] = "adaptive"
    use_memory: bool = Field(default=True, strict=True)
    task: Literal["auto", "general", "recall", "recommend", "rewrite", "compare"] = "auto"
    preference_key: str | None = Field(None, min_length=1, max_length=100)
    instruction: str | None = Field(None, min_length=1, max_length=500)
    situation: str | None = Field(None, pattern=r"^[A-Za-z0-9_-]{1,40}$")
    cost: float = Field(0.15, ge=0, le=1, strict=True)
    _unicode = field_validator("instruction", "preference_key")(
        lambda v: valid_unicode(v) if v is not None else v
    )


class Features(Contract):
    personal: bool
    temporal: bool
    prior: bool
    scoped: bool
    choice: bool
    supplied: bool
    ambiguous: bool
    explicit: bool
    cost: float

    def vector(self):
        return [1.0, *(float(v) for v in self.model_dump().values())]


class HistoryUtility(Contract):
    influence: bool = False
    excluded: dict[str, int] = Field(default_factory=dict)
    conflict: bool = False
    clarification: bool = False


class HistoryEvidence(Contract):
    category: Category
    rank: int
    relevance: float
    confidence: float | None


class HistoryTrace(Contract):
    decision: HistoryDecision
    policy: str
    score: float
    categories: tuple[Category, ...] = ()
    signals: tuple[str, ...] = ()
    retrieved: bool = False
    selected: tuple[HistoryEvidence, ...] = ()
    utility: HistoryUtility = HistoryUtility()
    retrieval_ms: float = 0.0


def features(question: str, options: HistoryRequest, scoped: bool, dated: bool) -> Features:
    q = question.casefold()

    def has(pattern):
        return bool(re.search(pattern, q))

    return Features(
        personal=has(r"\b(i|my|me|mine|our|we|usual)\b|我|平时|偏好|习惯"),
        temporal=dated
        or has(
            r"\b(when|last|before|previously|used to|yesterday|20\d\d)\b|以前|上次|什么时候|曾经"
        ),
        prior=has(r"\b(remember|recall|history|past|earlier|previous|again)\b|记录|记得|之前|上回"),
        scoped=scoped,
        choice=options.task == "compare"
        or has(r"\b(chose|choose|decid\w*|decision\w*|picked)\b|决定|决策|选择"),
        supplied=options.task in {"general", "rewrite"}
        or has(r"^(translate|summarize|rewrite|翻译|改写|概括).{0,55}[:：]"),
        ambiguous=not scoped
        and not options.preference_key
        and has(
            r"^(what about (it|that)|which one|same as before|do that|"
            r"那个呢|照旧|和上次一样)[?？. ]*$"
        ),
        explicit=options.preference_key is not None
        or options.task in {"recall", "recommend", "compare"},
        cost=options.cost,
    )


Scorer = Callable[[Features], float]


def fit(examples: Iterable[tuple[Features, bool]]) -> Scorer:
    """Tiny regularized logistic gate; trains only on the supplied feature rows."""
    rows = list(examples)
    if {label for _, label in rows} != {True, False}:
        raise ValueError("Both classes required")
    weights = [0.0] * len(rows[0][0].vector())

    def score(row):
        z = sum(a * b for a, b in zip(weights, row.vector(), strict=True))
        return 1 / (1 + math.exp(-max(-30, min(z, 30))))

    for _ in range(100):
        for row, label in rows:
            err = float(label) - score(row)
            for i, x in enumerate(row.vector()):
                weights[i] += 0.12 * (err * x - 0.003 * weights[i])
    return score


# Training examples are separate from all evaluation fixtures.
_learned = fit(
    (features(q, HistoryRequest(task=task), project, False), label)
    for q, task, project, label in [
        ("Where is my office?", "auto", False, True),
        ("我上次的面试", "auto", False, True),
        ("What did we choose?", "auto", False, True),
        ("take notes", "general", False, False),
        ("History of ceramics", "auto", False, False),
        ("Rewrite my email: hello", "auto", False, False),
        ("Look up the deadline", "recall", True, True),
        ("recommend", "recommend", False, True),
        ("Who wrote it?", "auto", False, False),
        ("Milestones", "auto", True, True),
        ("How do cells divide?", "auto", False, False),
        ("Recall our plan", "auto", False, True),
    ]
)


def gate(
    question: str,
    options: HistoryRequest,
    *,
    scoped=False,
    dated=False,
    model: Scorer | None = None,
) -> HistoryTrace:
    d = HistoryDecision
    f = features(question, options, scoped, dated)

    def result(decision, score=0.0, categories=(), reason=None):
        return HistoryTrace(
            policy=options.policy,
            decision=decision,
            score=round(score, 4),
            categories=categories,
            signals=(reason,)
            if reason
            else tuple(k for k, v in f.model_dump().items() if v is True),
            utility=HistoryUtility(clarification=decision == d.ASK_CLARIFICATION),
        )

    if not options.use_memory or options.policy == "never":
        return result(d.NO_HISTORY, reason="disabled")
    if options.policy in ("always", "existing"):
        return result(d.RETRIEVE_MULTIPLE, 1, ALL)
    if options.instruction or re.search(
        r"^(?:for (?:today|this .{1,45}),? use |use .{1,40} (?:today|for this)|"
        r"(?:今天|这次|本次).{0,20}用)",
        question,
        re.I,
    ):
        return result(d.SESSION_ONLY, reason="current_instruction")
    if f.ambiguous:
        return result(d.ASK_CLARIFICATION)
    score = min(
        1.0,
        max(
            0.0,
            0.04
            + 0.6 * f.personal
            + 0.37 * f.prior
            + 0.17 * f.temporal
            + 0.52 * f.scoped
            + 0.66 * f.explicit
            + 0.12 * f.choice
            - 0.8 * f.supplied
            - 0.24 * f.cost,
        ),
    )
    if options.policy == "learned":
        score = _learned(f)
    if options.policy == "model":
        if not model:
            return result(d.NO_HISTORY, reason="model_unavailable")
        score = model(f)
        if not math.isfinite(score) or not 0 <= score <= 1:
            return result(d.NO_HISTORY, reason="invalid_score")
    if score < 0.48:
        return result(d.NO_HISTORY, score)
    if scoped:
        return result(d.RETRIEVE_PROJECT, score, ("project", "profile"))
    if f.choice:
        return result(d.RETRIEVE_DECISIONS, score, ("decisions",))
    if options.preference_key:
        return result(d.RETRIEVE_PROFILE, score, ("profile",))
    if f.temporal or f.prior:
        return result(d.RETRIEVE_EPISODIC, score, ("episodic", "profile"))
    if options.task == "recall":
        return result(d.RETRIEVE_MULTIPLE, score, ALL)
    return result(d.RETRIEVE_PROFILE, score, ("profile",))

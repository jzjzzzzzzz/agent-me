"""Explicit owner choices; recommendations are not memory mutations or verified claims."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from random import Random
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import AwareDatetime, Field, ValidationError, model_validator

from .chat_recall import canonical_key
from .history import Contract, HistoryRequest, HistoryTrace, HistoryUtility, gate
from .knowledge import RECORD_MATCHING
from .memory import Entry, MemoryConflict, MemoryInputError, MemoryNotFound, Store
from .memory_models import TemporalQuery
from .memory_time import utc

Option = Annotated[str, Field(min_length=1, max_length=72)]
PREFIX = "decisions.v3."


class Choice(Contract):
    context: str = Field(min_length=1, max_length=340)
    alternatives: list[Option] = Field(min_length=2, max_length=8)
    constraints: list[Option] = Field(default_factory=list, max_length=6)
    project_id: str | None = Field(None, min_length=1, max_length=100)

    @model_validator(mode="after")
    def unique(self):
        if len({canonical_key(x) for x in self.alternatives}) != len(self.alternatives):
            raise ValueError("Alternatives must be distinct")
        return self


class Observation(Choice):
    selected: Option
    rationale: str = Field(min_length=1, max_length=320)
    timestamp: AwareDatetime
    confidence: float = Field(1.0, ge=0, le=1, strict=True)
    sensitivity: Literal["private", "sensitive"] = "private"

    @model_validator(mode="after")
    def selected_known(self):
        if self.selected not in self.alternatives:
            raise ValueError("Selection must belong to alternatives")
        return self


class Feedback(Contract):
    expected_revision: int = Field(ge=1, strict=True)
    outcome: Literal["positive", "mixed", "negative"]
    note: str = Field(min_length=1, max_length=220)


class Recorded(Observation):
    outcome: Literal["positive", "mixed", "negative"] | None = None
    feedback: str | None = Field(None, max_length=220)
    feedback_at: AwareDatetime | None = None


class Historical(Contract):
    id: str
    revision: int
    observed_at: AwareDatetime
    decision: Recorded
    rejected: list[Option]


class Compare(Choice):
    use_memory: bool = Field(True, strict=True)
    method: Literal["random", "frequency", "nearest", "weighted", "pairwise"] = "weighted"
    exclude: list[Option] = Field(default_factory=list, max_length=8)
    target_id: str | None = Field(None, min_length=1, max_length=100)
    before: AwareDatetime | None = None
    seed: int = Field(73, ge=0, le=2147483647, strict=True)

    @model_validator(mode="after")
    def exclusions(self):
        if not set(self.exclude) <= set(self.alternatives):
            raise ValueError("Exclude only listed alternatives")
        return self


class Estimate(Contract):
    status: Literal["recommendation", "abstain"]
    reason: Literal[
        "no_history", "ranked", "no_eligible_history", "tie", "no_feasible_choice", "weak_support"
    ]
    ranking: list[Option] = Field(default_factory=list)
    confidence: float = 0.0
    evidence: list[str] = Field(default_factory=list)
    method: str
    history_trace: HistoryTrace | None = None


def entry(key: str, record: Recorded) -> Entry:
    text = record.model_dump_json(exclude_none=True)
    if len(text) > 2000:
        raise MemoryInputError("Decision exceeds the memory budget")
    return Entry(
        kind="decision",
        key=key,
        content=text,
        entity_id=record.project_id,
        sensitivity=record.sensitivity,
        occurred_at=record.timestamp,
        confidence=record.confidence,
    )


def propose(store: Store, data: Observation):
    if utc(data.timestamp) > datetime.now(UTC):
        raise MemoryInputError("Cannot record a future choice")
    return store.add(entry(PREFIX + uuid4().hex, Recorded(**data.model_dump())))


def history(
    store: Store, project: str | None = None, before: datetime | None = None
) -> list[Historical]:
    # Query time and observation time apply independently. Never learn a later outcome.
    cutoff = min(utc(before) or datetime.now(UTC), datetime.now(UTC))
    rows = store.select(
        TemporalQuery(entity_id=project, as_of=cutoff, known_at=cutoff),
        chat_scope=True,
        adaptive_kinds=("decision",),
    )
    output = []
    for row in rows:
        r = row["record"]
        if not r["key"].startswith(PREFIX) or r["entity_id"] != project or r["source"] != "manual":
            continue
        try:
            item = Recorded.model_validate_json(r["content"])
        except ValidationError:
            continue
        if (
            item.project_id != project
            or item.sensitivity == "sensitive"
            or utc(item.timestamp) != utc(r["occurred_at"])
            or utc(item.timestamp) >= cutoff
            or utc(r["updated_at"]) >= cutoff
            or item.confidence != r["confidence"]
        ):
            continue
        if item.feedback_at is None or utc(item.feedback_at) >= cutoff:
            item = item.model_copy(update={"feedback_at": None, "outcome": None, "feedback": None})
        output.append(
            Historical(
                id=r["id"],
                revision=r["revision"],
                observed_at=r["updated_at"],
                decision=item,
                rejected=[a for a in item.alternatives if a != item.selected],
            )
        )
    return sorted(output, key=lambda x: x.decision.timestamp, reverse=True)


def feedback(store: Store, item_id: str, data: Feedback):
    original = next((r for r in store.entries() if r["id"] == item_id), None)
    if not original or original["status"] != "confirmed" or not original["key"].startswith(PREFIX):
        raise MemoryNotFound("Confirmed decision not found")
    record = next((x for x in history(store, original["entity_id"]) if x.id == item_id), None)
    if not record or record.revision != data.expected_revision:
        raise MemoryConflict("Review the current decision")
    revised = record.decision.model_copy(
        update={"outcome": data.outcome, "feedback": data.note, "feedback_at": datetime.now(UTC)}
    )
    return store.edit(item_id, entry(original["key"], revised), data.expected_revision)


def similarity(a, b):
    left, right = RECORD_MATCHING.terms(a), RECORD_MATCHING.terms(b)
    return len(left & right) / max(1, len(left | right))


def rank(query: Compare, records: list[Historical]) -> Estimate:
    allowed = [x for x in query.alternatives if x not in query.exclude]

    def abstain(reason):
        return Estimate(status="abstain", method=query.method, reason=reason)

    if not query.use_memory:
        return abstain("no_history")
    if not allowed:
        return abstain("no_feasible_choice")
    if query.method == "random":
        Random(query.seed).shuffle(allowed)
        return Estimate(
            status="recommendation",
            ranking=allowed,
            method="random",
            reason="ranked",
            confidence=1 / len(allowed),
        )
    examples = []
    seen = set()
    cutoff = utc(query.before) or datetime.now(UTC)
    for row in records:
        item = row.decision
        if (
            row.id == query.target_id
            or item.project_id != query.project_id
            or utc(item.timestamp) >= cutoff
            or utc(row.observed_at) >= cutoff
            or item.selected not in allowed
            or item.sensitivity == "sensitive"
        ):
            continue
        key = (canonical_key(item.context), item.selected, utc(item.timestamp))
        if key in seen:
            continue
        seen.add(key)
        match = similarity(query.context, item.context)
        constraints = similarity(" ".join(query.constraints), " ".join(item.constraints))
        if query.method != "frequency" and not match and not constraints:
            continue
        factor = 1.0
        if item.feedback_at and utc(item.feedback_at) < cutoff:
            factor = {"positive": 1.25, "negative": -0.6, "mixed": 0.5}.get(item.outcome, 1.0)
        weight = (0.75 * match + 0.25 * constraints) * item.confidence * factor
        examples.append((match, weight, row))
    if not examples:
        return abstain("no_eligible_history")
    if query.method == "nearest":
        examples = [max(examples, key=lambda x: (x[0], x[2].decision.timestamp))]
    scores = Counter({x: 0.0 for x in allowed})
    for _, weight, row in examples:
        choice = row.decision.selected
        if query.method == "pairwise":
            for rejected in set(row.rejected) & set(allowed):
                scores[choice] += weight
                scores[rejected] -= weight
        else:
            scores[choice] += 1 if query.method in ("frequency", "nearest") else weight
    order = sorted(allowed, key=lambda a: -scores[a])
    if scores[order[0]] <= 0:
        return abstain("weak_support")
    margin = scores[order[0]] - (scores[order[1]] if len(order) > 1 else 0.0)
    if margin < 1e-8:
        return abstain("tie")
    certainty = round(margin / (1 + sum(abs(x) for x in scores.values())), 4)
    return Estimate(
        status="recommendation",
        method=query.method,
        ranking=order,
        confidence=certainty,
        evidence=[f"memory/{r.id}@{r.revision}" for _, _, r in examples[:20]],
        reason="ranked",
    )


def gated_rank(query: Compare, load: Callable[[], list[Historical]]) -> Estimate:
    """Only a structured comparison may consult the decision corpus."""
    trace = gate(query.context, HistoryRequest(task="compare", use_memory=query.use_memory))
    retrieve = bool(trace.categories) and query.method != "random"
    if not retrieve and query.method != "random":
        query = query.model_copy(update={"use_memory": False})
    result = rank(query, load() if retrieve else [])
    trace = trace.model_copy(
        update={
            "retrieved": retrieve,
            "utility": HistoryUtility(
                influence=bool(result.evidence), clarification=trace.utility.clarification
            ),
        }
    )
    return result.model_copy(update={"history_trace": trace})


def compare(store: Store, query: Compare) -> Estimate:
    return gated_rank(query, lambda: history(store, query.project_id, query.before))

"""Local pull-based event stream. Inbox delivery never executes a tool."""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Literal

from pydantic import AwareDatetime, Field

from .audit import record
from .history import Contract
from .identity_schema import records
from .memory import MemoryConflict, MemoryNotFound, Store
from .memory_time import active_at, utc

Trigger = Literal[
    "deadline", "task", "conflict", "stale", "decision", "follow_up", "review", "reminder"
]
Feedback = Literal["dismiss", "snooze", "helpful", "unhelpful"]


class ExecutionPolicy(Contract):
    enabled: bool = Field(False, strict=True)
    quiet_start: int = Field(22, ge=0, le=23, strict=True)
    quiet_end: int = Field(8, ge=0, le=23, strict=True)
    zone_minutes: int = Field(0, ge=-720, le=840, strict=True)
    daily_limit: int = Field(3, ge=1, le=20, strict=True)
    cooldown_hours: int = Field(48, ge=1, le=720, strict=True)
    muted_projects: list[str] = Field(default_factory=list, max_length=100)
    minimum_confidence: float = Field(0.7, ge=0, le=1, strict=True)
    delivery: Literal["in_app"] = "in_app"


class Event(Contract):
    trigger: Trigger
    reference: str
    revision: int
    hours: float
    confidence: float = 1.0
    project_id: str | None = None

    @property
    def fingerprint(self):
        return sha256(f"{self.trigger}:{self.reference}:{self.revision}".encode()).hexdigest()


class Recommendation(Contract):
    id: str
    trigger: Trigger
    reference: str
    priority: int
    confidence: float
    hours: float


class Receipt(Contract):
    id: str
    trigger: Trigger
    at: AwareDatetime
    feedback: Feedback | None = None
    snooze_until: AwareDatetime | None = None


class Inbox(Contract):
    policy: ExecutionPolicy = ExecutionPolicy()
    revision: int = 1
    receipts: list[Receipt] = Field(default_factory=list, max_length=500)
    dismissed: list[str] = Field(default_factory=list, max_length=2000)


class Review(Contract):
    owner_id: str = Field(min_length=1, max_length=100)
    revision: int = Field(ge=1, strict=True)


class Configure(Review):
    policy: ExecutionPolicy


class Respond(Review):
    id: str = Field(pattern=r"^[0-9a-f]{64}$")
    feedback: Feedback
    snooze_hours: int = Field(24, ge=1, le=720, strict=True)


class Delivery(Contract):
    owner_id: str
    state: Inbox
    recommendations: list[Recommendation] = Field(default_factory=list)


def condition(event: Event, policy: ExecutionPolicy) -> int:
    if event.confidence < policy.minimum_confidence or event.project_id in policy.muted_projects:
        return 0
    hours = event.hours
    return {
        "conflict": 100 if -24 <= hours <= 72 else 0,
        "deadline": 90 if -168 <= hours <= 48 else 0,
        "task": 50 if hours <= -72 else 0,
        "stale": 30 if hours <= -720 else 0,
        "decision": 60 if hours <= -24 else 0,
        "follow_up": 45 if hours <= -168 else 0,
        "review": 70 if hours <= 0 else 0,
        "reminder": 55 if 0 <= hours <= 48 else 0,
    }[event.trigger]


def recommend(events: list[Event], state: Inbox, now: datetime) -> list[Recommendation]:
    p = state.policy
    hour = (utc(now) + timedelta(minutes=p.zone_minutes)).hour
    if not p.enabled or (hour - p.quiet_start) % 24 < (p.quiet_end - p.quiet_start) % 24:
        return []
    room = p.daily_limit - sum(r.at > now - timedelta(days=1) for r in state.receipts)
    latest = {r.id: r for r in state.receipts}
    suggestions = {}
    for e in events:
        score = condition(e, p)
        key = e.fingerprint
        if not score or key in state.dismissed:
            continue
        old = latest.get(key)
        if old:
            if old.snooze_until:
                if old.snooze_until > now:
                    continue
            elif old.at + timedelta(hours=p.cooldown_hours) > now:
                continue
        suggestions[key] = Recommendation(
            id=key,
            trigger=e.trigger,
            reference=e.reference,
            priority=score,
            confidence=e.confidence,
            hours=round(e.hours, 1),
        )
    return sorted(suggestions.values(), key=lambda x: (-x.priority, x.hours, x.id))[: max(room, 0)]


def events(db, now):
    owner = db.execute("SELECT value FROM workspace WHERE key='owner_id'").fetchone()[0]
    binding = db.execute("SELECT value FROM workspace WHERE key='owner_entity_id'").fetchone()
    projects = {
        r["id"]: r
        for r in records(db, "entities")
        if r["kind"] == "project"
        and r["owner_id"] == owner
        and r["status"] == "confirmed"
        and r["sensitivity"] != "sensitive"
    }
    allowed = {None, *projects}
    if binding and any(
        r["id"] == binding[0] and r["sensitivity"] != "sensitive" and r["status"] == "confirmed"
        for r in records(db, "entities")
    ):
        allowed.add(binding[0])

    def event(kind, r, when, project=None, confidence=1.0):
        return Event(
            trigger=kind,
            reference=r["id"],
            revision=r["revision"],
            project_id=project,
            hours=(utc(when) - now).total_seconds() / 3600,
            confidence=confidence,
        )

    tasks = [
        t
        for t in records(db, "tasks")
        if t["status"] == "open"
        and t["sensitivity"] != "sensitive"
        and t["owner_id"] == owner
        and t["project_id"] in {None, *projects}
    ]
    due = Counter(utc(t["due_at"]) for t in tasks if t["due_at"])
    activity = {key: utc(r["updated_at"]) for key, r in projects.items()}
    for t in tasks:
        project = t["project_id"]
        if project:
            activity[project] = max(activity[project], utc(t["updated_at"]))
        if t["due_at"]:
            yield event(
                "conflict" if due[utc(t["due_at"])] > 1 else "deadline", t, t["due_at"], project
            )
        else:
            yield event("task", t, t["updated_at"], project)
    denied = Store.blocked_sources(db)
    for r in db.execute(
        "SELECT * FROM entries WHERE status!='superseded' AND sensitivity!='sensitive'"
    ):
        item = dict(r)
        scope = r["entity_id"]
        if (
            r["id"] in denied
            or scope not in allowed
            or r["owner_id"] != owner
            or not active_at(item, now)
        ):
            continue
        if scope in activity:
            activity[scope] = max(activity[scope], utc(r["updated_at"]))
        confidence = r["confidence"] if r["confidence"] is not None else 0.75
        if r["status"] == "pending" and r["kind"] in {"decision", "preference"}:
            yield event(
                "review" if r["kind"] == "preference" else "decision",
                r,
                r["updated_at"],
                scope,
                confidence,
            )
        elif r["status"] == "confirmed" and r["belief"] == "known":
            if r["valid_until"]:
                yield event("reminder", r, r["valid_until"], scope, confidence)
            elif r["kind"] == "decision" and r["key"].startswith("decisions.v3."):
                from pydantic import ValidationError

                from .decisions import Recorded

                try:
                    choice = Recorded.model_validate_json(r["content"])
                except ValidationError:
                    continue
                if not choice.outcome and choice.sensitivity != "sensitive":
                    yield event("follow_up", r, r["updated_at"], scope, confidence)
    for key, r in projects.items():
        yield event("stale", r, activity[key], key)


def process(
    store: Store, action: Configure | Review | Respond | None = None, *, clock=None
) -> Delivery:
    now = clock or datetime.now(UTC)
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE" if action else "BEGIN")
        owner = db.execute("SELECT value FROM workspace WHERE key='owner_id'").fetchone()[0]
        row = db.execute("SELECT value FROM workspace WHERE key='inbox.v1'").fetchone()
        state = Inbox.model_validate_json(row[0]) if row else Inbox()
        if not action:
            return Delivery(owner_id=owner, state=state)
        if action.owner_id != owner or action.revision != state.revision:
            raise MemoryConflict("Inbox changed; refresh before continuing")
        updates = {}
        items = []
        if isinstance(action, Configure):
            updates["policy"] = action.policy
        elif isinstance(action, Respond):
            last = next((r for r in reversed(state.receipts) if r.id == action.id), None)
            if last is None or last.feedback:
                raise MemoryNotFound("No open suggestion")
            if action.feedback in ("dismiss", "unhelpful"):
                if len(state.dismissed) >= 2000:
                    raise MemoryConflict("Dismissal limit reached; reset inbox")
                updates["dismissed"] = [*state.dismissed, last.id]
            revised = last.model_copy(
                update={
                    "feedback": action.feedback,
                    "snooze_until": now + timedelta(hours=action.snooze_hours)
                    if action.feedback == "snooze"
                    else None,
                }
            )
            updates["receipts"] = [revised if r is last else r for r in state.receipts]
        elif state.policy.enabled:
            items = recommend(list(events(db, now)), state, now)
            updates["receipts"] = (
                state.receipts + [Receipt(id=x.id, trigger=x.trigger, at=now) for x in items]
            )[-500:]
        if updates and (items or type(action) is not Review):
            state = state.model_copy(update={**updates, "revision": state.revision + 1})
            db.execute(
                "INSERT OR REPLACE INTO workspace VALUES ('inbox.v1',?)", (state.model_dump_json(),)
            )
            record(db, "inbox.update", counts={"delivered": len(items)})
        return Delivery(owner_id=owner, state=state, recommendations=items)

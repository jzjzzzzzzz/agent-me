"""Owner-initiated observations. Never ingest generated text as independent evidence."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Literal

from pydantic import AwareDatetime, Field, model_validator

from .audit import record
from .history import Contract
from .learning_policy import matches_prefix, settings
from .memory import (
    Entry,
    MemoryConflict,
    MemoryInputError,
    MemoryPermissionDenied,
    Store,
    memory_digest,
    record_digest,
)
from .memory_time import active_at, utc


class Signal(Contract):
    origin: Literal["feedback", "correction", "completed_task", "project_update"]
    project_id: str | None = Field(None, max_length=100)
    key: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z][A-Za-z0-9._@-]+$")
    kind: Literal["fact", "preference", "event"] = "preference"
    quote: str = Field(min_length=1, max_length=1000)
    until: AwareDatetime | None = None
    task_id: str | None = Field(None, min_length=1, max_length=100)
    task_revision: int | None = Field(None, ge=1, strict=True)

    @model_validator(mode="after")
    def origin_contract(self):
        if self.origin == "completed_task":
            if self.kind != "event" or not self.task_id or not self.task_revision:
                raise ValueError("Expected completed task ID and revision")
        elif self.task_id or self.task_revision:
            raise ValueError("Unexpected source")
        if self.origin == "project_update" and not self.project_id:
            raise ValueError("Project required")
        return self


class ProposalReceipt(Contract):
    outcome: Literal["created", "duplicate", "forgotten"]
    id: str | None = None
    revision: int | None = None
    conflicts: int = 0


def propose_signal(store: Store, signal: Signal) -> ProposalReceipt:
    with store.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        policy = settings(db)["policy"]
        source_kind = {"project_update": "project", "completed_task": "event"}.get(
            signal.origin, "conversation"
        )
        if (
            source_kind not in policy["source_kinds"]
            or "private" not in policy["labels"]
            or matches_prefix(signal.key, policy["blocked_key_prefixes"])
        ):
            raise MemoryPermissionDenied("Learning policy blocks this observation")
        store._chat_subjects(db, signal.project_id, False)
        when = None
        source = "owner:" + signal.origin
        if signal.task_id:
            row = db.execute("SELECT data_json FROM tasks WHERE id=?", (signal.task_id,)).fetchone()
            task = json.loads(row[0]) if row else {}
            if (
                task.get("revision") != signal.task_revision
                or task.get("status") != "completed"
                or task["sensitivity"] == "sensitive"
                or task.get("project_id") != signal.project_id
                or task.get("title") != signal.quote
            ):
                raise MemoryConflict("Only a live completed task title can be captured")
            when = utc(task["updated_at"])
            source = f"task:{signal.task_id}@{signal.task_revision}"
        if signal.until and utc(signal.until) <= datetime.now(UTC):
            raise MemoryInputError("Temporary retention must end in the future")
        item = Entry(
            kind=signal.kind,
            key=signal.key,
            entity_id=signal.project_id,
            content=signal.quote,
            valid_until=signal.until,
            occurred_at=when,
            confidence=1.0 if when else None,
        )
        data = item.model_dump(mode="json")
        digest = record_digest(data)
        generic = memory_digest(item.kind, item.key, item.content, entity_id=item.entity_id)
        if db.execute(
            "SELECT 1 FROM forgotten WHERE digest IN (?,?)", (digest, generic)
        ).fetchone():
            return ProposalReceipt(outcome="forgotten")
        if db.execute("SELECT 1 FROM memory_digests WHERE digest=?", (digest,)).fetchone():
            return ProposalReceipt(outcome="duplicate")
        saved = store._insert(db, item, source=source)
        conflicts = store._conflicts(db, saved)
        record(db, "learning.signal", counts={"created": 1, "conflicts": len(conflicts)})
        return ProposalReceipt(
            outcome="created", id=saved["id"], revision=1, conflicts=len(conflicts)
        )


class Moment(Contract):
    id: str
    key: str
    value: str
    revision: int
    source: str
    status: str
    change: str
    at: str
    project_id: str | None
    confidence: float | None
    expiry: str | None
    superseded_by: str | None


def timeline(store: Store, project_id: str | None = None) -> list[Moment]:
    """Show reviewed preference history, not a second copy of its text."""
    result = []
    now = datetime.now(UTC)
    with store.connect() as db:
        db.execute("BEGIN")
        _, owner = store._chat_subjects(db, project_id, False)
        if owner and store._entity(db, owner)["sensitivity"] == "sensitive":
            owner = None
        denied = store.blocked_sources(db)
        for row in db.execute("""
            SELECT r.*,e.revision AS current_revision FROM revisions r JOIN entries e ON e.id=r.id
            WHERE r.kind='preference' AND e.kind=r.kind AND e.entity_id IS r.entity_id
            AND r.sensitivity!='sensitive' AND e.sensitivity!='sensitive'
            AND r.status IN ('confirmed','superseded')
            ORDER BY r.updated_at DESC,r.rowid DESC
        """):
            item = dict(row)
            if item["id"] in denied or item["entity_id"] not in {None, owner, project_id}:
                continue
            state = item["belief"]
            if item["status"] == "superseded":
                state = "superseded"
            elif item["revision"] != item["current_revision"]:
                state = "historical"
            elif not active_at(item, now):
                state = (
                    "expired"
                    if item["valid_until"] and utc(item["valid_until"]) <= now
                    else "future"
                )
            elif item["valid_until"]:
                state = "temporary"
            result.append(
                Moment(
                    id=item["id"],
                    key=item["key"],
                    revision=item["revision"],
                    value=item["content"],
                    change=item["change"],
                    source=item["source"],
                    status=state,
                    project_id=item["entity_id"],
                    confidence=item["confidence"],
                    expiry=item["valid_until"],
                    superseded_by=item["superseded_by"],
                    at=item["updated_at"],
                )
            )
            if len(result) >= 200:
                break
    return result

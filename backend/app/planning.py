"""Read-only project agenda. No scheduling outside the local workspace."""

from collections import Counter
from datetime import UTC, datetime
from typing import Literal

from pydantic import AwareDatetime

from .history import Contract
from .identity_schema import records
from .memory import Store
from .memory_time import utc


class AgendaItem(Contract):
    id: str
    revision: int
    title: str
    priority: Literal["low", "normal", "high"]
    project_id: str | None
    project: str | None
    status: Literal["ready", "blocked", "completed"]
    due_at: AwareDatetime | None
    waiting: int
    conflict: bool


def agenda(store: Store) -> list[AgendaItem]:
    with store.connect() as db:
        db.execute("BEGIN")
        owner = db.execute("SELECT value FROM workspace WHERE key='owner_id'").fetchone()[0]
        projects = {
            e["id"]: e["name"]
            for e in records(db, "entities")
            if e["owner_id"] == owner
            and e["kind"] == "project"
            and e["status"] == "confirmed"
            and e["sensitivity"] != "sensitive"
        }
        tasks = {
            t["id"]: t
            for t in records(db, "tasks")
            if t["owner_id"] == owner
            and t["sensitivity"] != "sensitive"
            and (t["project_id"] is None or t["project_id"] in projects)
        }
    due = Counter(utc(t["due_at"]) for t in tasks.values() if t["status"] == "open" and t["due_at"])
    result = []
    for t in tasks.values():
        waiting = sum(
            tasks.get(x, {}).get("status") != "completed" for x in t.get("depends_on", [])
        )
        complete = t["status"] == "completed"
        when = utc(t["due_at"])
        result.append(
            AgendaItem(
                id=t["id"],
                revision=t["revision"],
                title=t["title"],
                project_id=t["project_id"],
                project=projects.get(t["project_id"]),
                priority=t.get("priority", "normal"),
                due_at=when,
                status="completed" if complete else "blocked" if waiting else "ready",
                waiting=waiting,
                conflict=not complete and due[when] > 1,
            )
        )
    return sorted(
        result,
        key=lambda x: (
            ("ready", "blocked", "completed").index(x.status),
            x.due_at or datetime.max.replace(tzinfo=UTC),
            ("high", "normal", "low").index(x.priority),
            x.title,
            x.id,
        ),
    )

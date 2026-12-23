from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from app.agency import Agency
from app.agency_models import PermissionInput, ToolInvocation
from app.memory import Entry, MemoryConflict, Store
from app.memory_models import MemoryExport
from app.owner_control import OwnerControl
from app.owner_models import WorkspacePurge
from app.proactive import (
    Configure,
    Event,
    ExecutionPolicy,
    Inbox,
    Respond,
    Review,
    process,
    recommend,
)
from app.reflection import Signal, propose_signal
from app.registry import REGISTRY


def execute(a, name, **args):
    plan = a.plan(ToolInvocation(tool=name, arguments=args, idempotency_key=uuid4().hex))
    a.approve(plan["id"], plan["revision"], plan["digest"])
    return a.execute(plan["id"])


def test_prerequisite_and_priority(tmp_path):
    store = Store(tmp_path)
    a = Agency(store)
    for name in ("tasks.create", "tasks.complete"):
        a.configure(name, PermissionInput(enabled=True), 1)
    task = execute(a, "tasks.create", title="Collect data", priority="high")["result"]["id"]
    dep = execute(a, "tasks.create", title="Fit", depends_on=[task])["result"]["id"]
    assert a.tasks()[0]["priority"] == "high"
    with pytest.raises(MemoryConflict):
        execute(a, "tasks.complete", task_id=dep, expected_revision=1)
    done = execute(a, "tasks.complete", task_id=task, expected_revision=1)
    execute(a, "tasks.complete", task_id=dep, expected_revision=1)
    with pytest.raises(MemoryConflict):
        a.rollback(done["id"])
    assert MemoryExport.model_validate(store.export()).tasks[0].priority == "high"
    signal = Signal(
        origin="completed_task",
        task_id=task,
        task_revision=2,
        kind="event",
        quote="Collect data",
        key="events.data",
    )
    assert propose_signal(store, signal).outcome == "created"
    assert propose_signal(store, signal).outcome == "duplicate"


def test_policy_delivery_and_feedback(tmp_path):
    store = Store(tmp_path)
    store.add(Entry(kind="preference", key="style", content="short"))
    store.add(Entry(kind="preference", key="style", content="private", sensitivity="sensitive"))
    hour = datetime.now(UTC) + timedelta(seconds=2)
    key = {"owner_id": store.owner_id}
    assert not process(store, Review(**key, revision=1)).recommendations
    policy = ExecutionPolicy(enabled=True, quiet_start=0, quiet_end=0, daily_limit=2)
    process(store, Configure(**key, revision=1, policy=policy))
    scan = Review(**key, revision=2)
    shown = process(store, scan, clock=hour)
    assert len(shown.recommendations) == 1
    with pytest.raises(MemoryConflict):
        process(store, scan)
    receipt = shown.recommendations[0]
    assert not process(store, Review(**key, revision=3), clock=hour).recommendations
    process(
        store,
        Respond(**key, revision=3, id=receipt.id, feedback="snooze", snooze_hours=2),
        clock=hour,
    )
    assert not process(
        store, Review(**key, revision=4), clock=hour + timedelta(hours=1)
    ).recommendations
    again = process(store, Review(**key, revision=4), clock=hour + timedelta(hours=3))
    assert again.recommendations
    process(store, Respond(**key, revision=5, id=receipt.id, feedback="dismiss"), clock=hour)
    assert not process(
        store, Review(**key, revision=6), clock=hour + timedelta(days=5)
    ).recommendations
    assert not Agency(store).plans()
    OwnerControl(store).purge(
        WorkspacePurge(expected_owner_id=key["owner_id"], confirmation="erase-personal-workspace")
    )
    assert process(store).state == Inbox()


def test_quiet_hours_and_project_rules():
    now = datetime(2026, 1, 3, 23, tzinfo=UTC)
    event = Event(trigger="conflict", reference="x", revision=1, hours=1, project_id="p")
    policy = ExecutionPolicy(enabled=True)
    assert not recommend([event], Inbox(policy=policy), now)
    day = now + timedelta(hours=12)
    assert len(recommend([event, event], Inbox(policy=policy), day)) == 1
    assert not recommend([event.model_copy(update={"confidence": 0.2})], Inbox(policy=policy), day)
    assert not recommend(
        [event], Inbox(policy=ExecutionPolicy(enabled=True, muted_projects=["p"])), day
    )


def test_timeout_rolls_back_real_effect(tmp_path, monkeypatch):
    a = Agency(Store(tmp_path))
    a.configure("notes.create", PermissionInput(enabled=True), 1)
    from dataclasses import replace

    monkeypatch.setitem(
        REGISTRY, "notes.create", replace(REGISTRY["notes.create"], timeout_seconds=0)
    )
    failed = execute(a, "notes.create", title="Ideas", content="One")
    assert failed["status"] == "failed" and not a.notes()


async def test_registry_and_inbox_are_private(personal):
    client, _ = personal
    h = {"Authorization": "Bearer " + "t" * 40}
    for name in ("inbox", "tools/registry"):
        path = "/api/v1/personal/" + name
        assert (await client.get(path)).status_code == 401
        r = await client.get(path, headers=h)
        assert r.status_code == 200 and "no-store" in r.headers["cache-control"]
    assert len(r.json()) == 3 and all(tool["approval"] == "exact_digest" for tool in r.json())


def test_agenda_portability_erasure_and_cycles(tmp_path):
    from app.memory import MemoryInputError
    from app.planning import agenda
    from app.portability import PortableMemory

    db = Store(tmp_path / "a")
    a = Agency(db)
    a.configure("tasks.create", PermissionInput(enabled=True), 1)
    when = "2032-10-05T18:00:00Z"
    first = execute(a, "tasks.create", title="Gather", priority="high", due_at=when)["result"]["id"]
    second = execute(a, "tasks.create", title="Draft", depends_on=[first], due_at=when)["result"][
        "id"
    ]
    rows = agenda(db)
    assert [r.status for r in rows] == ["ready", "blocked"]
    assert rows[0].conflict and rows[1].waiting == 1
    with pytest.raises(MemoryConflict):
        OwnerControl(db).delete_output("tasks", first, 1)
    new = Store(tmp_path / "b")
    importer = PortableMemory(new)
    snapshot = MemoryExport.model_validate(db.export()).model_dump(mode="json")
    preview = importer.preview(snapshot)
    importer.apply(snapshot, preview["digest"])
    assert agenda(new) == rows
    snapshot["tasks"][0]["depends_on"] = [second]
    with pytest.raises(MemoryInputError, match="Cyclic"):
        PortableMemory(Store(tmp_path / "c")).preview(snapshot)


def test_rolled_back_completion_cannot_teach_a_claim(tmp_path):
    from app.memory_models import TemporalQuery

    db = Store(tmp_path)
    a = Agency(db)
    for name in ("tasks.create", "tasks.complete"):
        a.configure(name, PermissionInput(enabled=True), 1)
    task = execute(a, "tasks.create", title="Submit draft")["result"]["id"]
    done = execute(a, "tasks.complete", task_id=task, expected_revision=1)
    obs = propose_signal(
        db,
        Signal(
            origin="completed_task",
            task_id=task,
            task_revision=2,
            key="events.submit",
            quote="Submit draft",
            kind="event",
        ),
    )
    db.confirm(obs.id, [])
    cutoff = datetime.now(UTC)
    assert db.select(TemporalQuery(), adaptive_kinds=("event",))
    a.rollback(done["id"])
    assert not db.select(TemporalQuery(known_at=cutoff), adaptive_kinds=("event",))


def test_revocation_between_review_and_execution_blocks_effect(tmp_path):
    from app.learning import LearningPipeline
    from app.memory_models import IngestionInput, SourceInput

    db = Store(tmp_path)
    pipeline = LearningPipeline(db)
    source = pipeline.register(SourceInput(kind="document", name="Brief"))
    pipeline.approve(source["id"])
    pipeline.ingest(source["id"], IngestionInput(mode="fields", content="fact topic: Travel"))
    memory = db.entries()[0]["id"]
    db.confirm(memory, [])
    a = Agency(db)
    a.configure("tasks.create", PermissionInput(enabled=True), 1)
    plan = a.plan(
        ToolInvocation(
            tool="tasks.create",
            arguments={"title": "Outline"},
            idempotency_key=uuid4().hex,
            source_ids=[memory],
        )
    )
    a.approve(plan["id"], plan["revision"], plan["digest"])
    pipeline.approve(source["id"], approved=False)
    with pytest.raises(MemoryConflict, match="authorized"):
        a.execute(plan["id"])
    assert not a.tasks()

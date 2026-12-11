"""Regressions for defects an independent audit of learning and disclosure confirmed."""

import asyncio

import httpx
import pytest

from app import provider
from app.config import Settings
from app.learning import LearningPipeline
from app.learning_policy import LearningPolicyManager
from app.memory import Entry, MemoryPermissionDenied, Store
from app.memory_models import IngestionInput, LearningPolicy, SourceInput


def approved_source(learning, name="Fictional source"):
    source = learning.register(SourceInput(kind="document", name=name))
    learning.approve(source["id"], expected_revision=1)
    return source["id"]


def test_a_forgotten_memory_is_not_learned_again_with_another_date(tmp_path):
    db = Store(str(tmp_path))
    learning = LearningPipeline(db)
    source = approved_source(learning)
    dated = IngestionInput(
        content="fact role: Fictional engineer", valid_from="2024-01-01T00:00:00Z"
    )
    memory = learning.ingest(source, dated)["items"][0]["memory_id"]
    db.delete(memory)

    again = learning.ingest(source, IngestionInput(content="fact role: Fictional engineer"))
    moved = learning.ingest(
        approved_source(learning, "Fictional other"),
        IngestionInput(content="fact role: Fictional engineer", valid_from="2025-01-01T00:00:00Z"),
    )

    assert [item["outcome"] for item in again["items"]] == ["forgotten"]
    assert [item["outcome"] for item in moved["items"]] == ["forgotten"]
    assert db.entries(True) == []


def test_a_key_prefix_rule_covers_compatibility_forms_of_the_key(tmp_path):
    db = Store(str(tmp_path))
    learning = LearningPipeline(db)
    source = approved_source(learning)
    LearningPolicyManager(db).configure(LearningPolicy(blocked_key_prefixes=["identity."]), 1)

    # Full-width letters read as the same field when the memory is recalled.
    run = learning.ingest(
        source, IngestionInput(content="fact ｉｄｅｎｔｉｔｙ.ｎａｍｅ: Fictional Name")
    )

    assert run["status"] == "failed"
    assert db.entries(True) == []


def test_replacing_a_sensitive_memory_needs_revision_bound_review(tmp_path):
    db = Store(str(tmp_path))
    learning = LearningPipeline(db)
    LearningPolicyManager(db).configure(LearningPolicy(require_revision_labels=["sensitive"]), 1)
    old = db.add(Entry(key="health.note", content="Fictional value", sensitivity="sensitive"))
    db.confirm(old["id"], [], 1)
    new = learning.ingest(
        approved_source(learning), IngestionInput(content="fact health.note: Fictional other")
    )["items"][0]["memory_id"]

    with pytest.raises(MemoryPermissionDenied):
        db.confirm(new, [old["id"]])

    current = {item["id"]: item["status"] for item in db.entries(True)}
    assert current == {old["id"]: "confirmed", new: "pending"}


def test_the_provider_request_ignores_a_proxy_from_the_environment(monkeypatch):
    monkeypatch.setenv("ALL_PROXY", "http://proxy.fixture.invalid:3128")
    seen = {}

    class Spy(httpx.AsyncClient):
        def stream(self, method, url, **kwargs):
            seen["trust_env"] = self.trust_env
            raise httpx.ConnectError("stopped before any connection")

    monkeypatch.setattr(provider.httpx, "AsyncClient", Spy)
    settings = Settings(
        _env_file=None,
        llm_base_url="http://model.fixture.invalid:11434/v1",
        llm_api_key="fixture-key",
        llm_model="fictional",
    )

    with pytest.raises(provider.ProviderError):
        asyncio.run(
            provider.request_completion(
                messages=[{"role": "user", "content": "fictional"}], settings=settings
            )
        )

    assert seen == {"trust_env": False}


def test_retention_and_live_records_are_not_treated_as_forgotten_text(tmp_path):
    db = Store(str(tmp_path))
    learning = LearningPipeline(db)
    source = approved_source(learning)
    text = "fact role: Fictional engineer"
    old = learning.ingest(
        source,
        IngestionInput(
            content=text, valid_from="2020-01-01T00:00:00Z", valid_until="2024-01-01T00:00:00Z"
        ),
    )["items"][0]["memory_id"]
    live = learning.ingest(source, IngestionInput(content=text, valid_from="2025-01-01T00:00:00Z"))
    db.confirm(old, [], 1)
    db.confirm(live["items"][0]["memory_id"], [], 1)

    # Removing a record without the owner forgetting its text, as retention does.
    with db.connect() as connection:
        db._delete(connection, old)
    later = learning.ingest(
        approved_source(learning, "Fictional other"),
        IngestionInput(content=text, valid_from="2027-01-01T00:00:00Z"),
    )
    assert [item["outcome"] for item in later["items"]] == ["created"]

    # The owner forgetting the newest one leaves the live record known when restated.
    db.delete(later["items"][0]["memory_id"])
    restated = learning.ingest(
        approved_source(learning, "Fictional third"),
        IngestionInput(content=text, valid_from="2025-01-01T00:00:00Z"),
    )
    assert [item["outcome"] for item in restated["items"]] == ["known"]


def test_an_unnamed_conflict_is_still_reported_before_strict_review(tmp_path):
    from app.memory import MemoryConflict

    db = Store(str(tmp_path))
    learning = LearningPipeline(db)
    LearningPolicyManager(db).configure(LearningPolicy(require_revision_labels=["sensitive"]), 1)
    old = db.add(Entry(key="health.note", content="Fictional value", sensitivity="sensitive"))
    db.confirm(old["id"], [], 1)
    new = learning.ingest(
        approved_source(learning), IngestionInput(content="fact health.note: Fictional other")
    )["items"][0]["memory_id"]

    with pytest.raises(MemoryConflict) as raised:
        db.confirm(new, [], 1)
    assert list(raised.value.conflicts) == [old["id"]]
    with pytest.raises(MemoryPermissionDenied):
        db.confirm(new, [old["id"]], 1)
    assert db.confirm(new, [old["id"]], 1, raised.value.conflicts)["status"] == "confirmed"


def test_relabelling_a_sensitive_memory_by_edit_does_not_skip_strict_review(tmp_path):
    db = Store(str(tmp_path))
    LearningPolicyManager(db).configure(LearningPolicy(require_revision_labels=["sensitive"]), 1)
    old = db.add(Entry(key="health.note", content="Fictional value", sensitivity="sensitive"))
    db.confirm(old["id"], [], 1)
    db.edit(old["id"], Entry(key="health.note", content="Fictional other", sensitivity="public"))

    with pytest.raises(MemoryPermissionDenied):
        db.confirm(old["id"], [])

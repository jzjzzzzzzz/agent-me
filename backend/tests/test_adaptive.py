from datetime import UTC, datetime, timedelta

import pytest

from app.adaptive import HistoryRun
from app.history import HistoryRequest, gate
from app.identity import IdentityStore
from app.memory import Entry, Store
from app.memory_models import EntityInput
from app.personal_agent import PersonalAgent
from app.retrieval import AskRequest, PersonalRetriever


def add(store, value, key="preferences.language", replace=None, **kw):
    new = store.add(Entry(kind="preference", key=key, content=value, **kw))
    store.confirm(new["id"], [replace] if replace else [])
    return new["id"]


def ask(store, project=None, options=None, **kw):
    return PersonalAgent(PersonalRetriever(store)).ask(
        AskRequest(
            question="What language do I prefer?",
            entity_id=project,
            history={"preference_key": "preferences.language", **(options or {})},
            **kw,
        )
    )


def test_gate_no_read_even_with_model_and_never(tmp_path, monkeypatch):
    store = Store(tmp_path)
    monkeypatch.setattr(store, "select", lambda *a, **k: pytest.fail("read"))
    for opts in (
        {"policy": "never"},
        {"policy": "always", "use_memory": False},
        {"instruction": "Use Java"},
    ):
        assert not ask(store, options=opts).history_trace.retrieved
    assert gate("Which one?", HistoryRequest()).utility.clarification
    assert not gate("rewrite my message: Monday", HistoryRequest()).categories
    assert gate("When did we visit?", HistoryRequest(policy="learned")).categories
    assert gate(
        "When did we visit?", HistoryRequest(policy="model"), model=lambda f: 0.91
    ).categories
    assert not gate("My visits", HistoryRequest(policy="model")).categories
    req = AskRequest(question="What is my name?", history={"policy": "model"})
    assert (
        HistoryRun(PersonalRetriever(store), req, model=lambda f: 0).answer(req).history_trace.score
        == 0
    )


def test_change_temporary_scope_and_forgotten_history(tmp_path):
    db = Store(tmp_path)
    p = IdentityStore(db)
    project = p.add(EntityInput(kind="project", name="Orchid"))["id"]
    p.confirm(project, 1)
    old = add(db, "Python")
    cutoff = datetime.now(UTC)
    add(db, "C++", replace=old)
    add(db, "Java", entity_id=project, valid_until=cutoff + timedelta(days=1))
    add(db, "Rust", key="preferences.language@lab")
    assert "C++" in ask(db).answer
    assert "Rust" in ask(db, options={"situation": "lab"}).answer
    assert "Java" in ask(db, project).answer
    assert "C++" in ask(db, project, as_of=cutoff + timedelta(days=2)).answer
    assert "Python" in ask(db, known_at=cutoff).answer
    assert "Python" not in ask(db, options={"instruction": "Use Java for this one"}).answer
    db.delete(old)
    assert "Python" not in ask(db, known_at=cutoff).model_dump_json()


@pytest.mark.parametrize(
    "fields",
    [
        dict(belief="inferred"),
        dict(belief="disputed"),
        dict(confidence=0.1),
        dict(sensitivity="sensitive"),
    ],
)
def test_reject_all_and_no_leak(tmp_path, fields):
    db = Store(tmp_path)
    add(db, "NeverQuote", **fields)
    result = ask(db)
    assert result.history_trace.retrieved and not result.history_trace.utility.influence
    assert not result.claims and "NeverQuote" not in result.model_dump_json()


async def test_chat_ask_and_verification(personal):
    client, settings = personal
    db = Store(settings.personal_data_dir)
    add(db, "PrivateValue")
    headers = {"Authorization": "Bearer " + "t" * 40}
    base = "/api/v1/personal/"
    payload = {
        "question": "What language do I prefer?",
        "history": {"preference_key": "preferences.language"},
    }
    for endpoint in ["ask", "chat"]:
        r = await client.post(base + endpoint, headers=headers, json=payload)
        assert r.status_code == 200, r.text
        assert "PrivateValue" in r.json()["answer"]
        assert "PrivateValue" not in str(r.json()["history_trace"])
    off = await client.post(base + "chat", headers=headers, json={**payload, "use_memory": False})
    assert off.status_code == 200 and not off.json()["history_trace"]["retrieved"]
    assert "PrivateValue" not in off.text
    for endpoint in ["ask", "retrieve"]:
        r = await client.post(
            base + endpoint, headers=headers, json={**payload, "history": {"use_memory": False}}
        )
        assert r.status_code == 200 and not r.json()["evidence"]


def test_project_alias_cannot_fall_back_to_another_project(tmp_path):
    db = Store(tmp_path)
    people = IdentityStore(db)
    project = people.add(EntityInput(kind="project", name="Garden", aliases=["园林"]))
    people.confirm(project["id"], 1)
    add(db, "Global")
    add(db, "Scoped", entity_id=project["id"])
    assert "Scoped" in ask(db, entity_alias="园林").answer
    result = ask(db, entity_alias="Missing")
    assert not result.evidence and result.history_trace.utility.clarification
    assert "Global" not in result.model_dump_json()


def test_project_does_not_inherit_unscoped_decisions(tmp_path):
    db = Store(tmp_path)
    p = IdentityStore(db)
    project = p.add(EntityInput(kind="project", name="Oasis"))["id"]
    p.confirm(project, 1)
    item = db.add(Entry(kind="decision", key="decisions.budget", content="Unscoped"))
    db.confirm(item["id"], [])
    agent = PersonalAgent(PersonalRetriever(db))
    result = agent.ask(AskRequest(question="Budget", entity_id=project, history={}))
    assert "Unscoped" not in result.model_dump_json() and not result.evidence

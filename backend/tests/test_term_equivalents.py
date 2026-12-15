import json

import pytest
from pydantic import ValidationError

from app.audit import AuditLog
from app.equivalence import EquivalenceManager, Equivalents
from app.knowledge import RECORD_MATCHING
from app.memory import MemoryConflict, MemoryInputError, Store
from app.memory_models import Entry
from app.owner_control import OwnerControl
from app.owner_models import EquivalencePolicy, TermEquivalence, WorkspacePurge
from app.personal_agent import PersonalAgent
from app.portability import PortableMemory
from app.retrieval import PersonalRetriever
from app.retrieval_models import AskRequest

H = {"Authorization": "Bearer " + "t" * 40}
BASE = "/api/v1/personal"
GROUPS = [["move", "搬"], ["Berlin", "柏林"], ["launch", "上线"], ["editing", "编辑器"]]


def policy(groups=GROUPS):
    return EquivalencePolicy(groups=[TermEquivalence(terms=group) for group in groups])


def seed(directory):
    store = Store(str(directory))
    for kind, key, content, occurred in [
        ("event", "events.relocation", "搬到了柏林", "2023-05-01T09:00:00Z"),
        ("fact", "project.deadline", "Orchid launches on 2027-03-01", None),
        ("preference", "preferences.vim", "Prefers Vim for editing", None),
    ]:
        item = store.add(Entry(kind=kind, key=key, content=content, occurred_at=occurred))
        store.confirm(item["id"], [], item["revision"])
    return store


def status(store, question):
    agent = PersonalAgent(PersonalRetriever(store, unbound_is_owner=True))
    return agent.ask(AskRequest(question=question, include_documents=False)).status


def test_owner_equivalents_answer_a_question_in_the_other_language_and_nothing_else(tmp_path):
    store = seed(tmp_path)
    questions = ["When did I move to Berlin?", "Orchid 什么时候上线？", "Which 编辑器 do I prefer?"]
    assert [status(store, question) for question in questions] == ["unknown"] * 3
    EquivalenceManager(store).configure(policy(), 1)
    assert [status(store, question) for question in questions] == ["known"] * 3
    # A paired word does not stand in for the rest of the question.
    for question in [
        "When did I move to Paris?",
        "Orchid 什么时候下线？",
        "When did I 搬 to Lisbon?",
    ]:
        assert status(store, question) == "unknown", question
    recalled = store.chat_recall("When did I move to Berlin?").matches
    assert [match.excerpt for match in recalled] == ["events.relocation: 搬到了柏林"]


def test_expansion_reads_inflections_and_chinese_as_written():
    equivalents = Equivalents(policy([["move", "搬"], ["上线", "launch"]]))
    assert equivalents.expand("Moved to Berlin", RECORD_MATCHING) == "Moved to Berlin 搬"
    assert equivalents.expand("Orchid 上线了", RECORD_MATCHING) == "Orchid 上线了 launch"
    # 上 and 线 apart are not 上线.
    assert equivalents.expand("线上的会", RECORD_MATCHING) == "线上的会"
    assert Equivalents().expand("Moved", RECORD_MATCHING) == "Moved"


def test_groups_are_validated_and_changes_are_reviewed_by_revision(tmp_path):
    for terms in [["move"], ["move", "Move"], ["move", " "], ["move", "a\nb"], ["x" * 61, "y"]]:
        with pytest.raises(ValidationError):
            TermEquivalence(terms=terms)
    assert TermEquivalence(terms=[" ｍｏｖｅ ", "搬"]).terms == ["move", "搬"]
    with pytest.raises(ValidationError):
        EquivalencePolicy(groups=[TermEquivalence(terms=["a", "b"])] * 201)
    store = Store(str(tmp_path))
    manager = EquivalenceManager(store)
    assert manager.settings() == {"revision": 1, "policy": {"groups": []}}
    assert manager.configure(policy(), 1)["revision"] == 2
    with pytest.raises(MemoryConflict):
        manager.configure(policy([]), 1)
    events = AuditLog(store).events()
    assert events[-1]["operation"] == "equivalence.configure"
    assert events[-1]["counts"] == {"groups": 4}
    assert "柏林" not in json.dumps(events) and "Berlin" not in json.dumps(events)


def test_equivalents_are_exported_imported_and_erased(tmp_path):
    source = seed(tmp_path / "source")
    EquivalenceManager(source).configure(policy(), 1)
    snapshot = source.export()
    assert snapshot["version"] == 10
    assert snapshot["term_equivalents"]["policy"]["groups"][1] == {"terms": ["Berlin", "柏林"]}
    destination = Store(str(tmp_path / "destination"))
    portable = PortableMemory(destination)
    portable.apply(snapshot, portable.preview(snapshot)["digest"])
    assert destination.export()["term_equivalents"] == snapshot["term_equivalents"]
    assert status(destination, "When did I move to Berlin?") == "known"
    # A destination whose owner already paired words is not empty.
    configured = Store(str(tmp_path / "configured"))
    EquivalenceManager(configured).configure(policy([["a", "b"]]), 1)
    with pytest.raises(MemoryConflict):
        PortableMemory(configured).preview(snapshot)
    # An older snapshot has none, and cannot claim to.
    legacy = {**snapshot, "version": 8}
    with pytest.raises(MemoryInputError, match="term equivalents"):
        PortableMemory(Store(str(tmp_path / "legacy-bad"))).preview(legacy)
    del legacy["term_equivalents"]
    restored = Store(str(tmp_path / "legacy"))
    PortableMemory(restored).apply(legacy, PortableMemory(restored).preview(legacy)["digest"])
    assert restored.export()["term_equivalents"] == {"revision": 1, "policy": {"groups": []}}
    OwnerControl(destination).purge(
        WorkspacePurge(
            expected_owner_id=destination.owner_id, confirmation="erase-personal-workspace"
        )
    )
    assert EquivalenceManager(destination).settings() == {"revision": 1, "policy": {"groups": []}}


async def test_equivalents_api_requires_the_token_and_a_current_revision(personal):
    client, config = personal
    path = BASE + "/retrieval/equivalents"
    body = {"expected_revision": 1, "policy": {"groups": [{"terms": ["move", "搬"]}]}}
    assert (await client.get(path)).status_code == 401
    assert (await client.post(path, json=body)).status_code == 401
    response = await client.get(path, headers=H)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    assert response.json() == {"revision": 1, "policy": {"groups": []}}
    changed = await client.post(path, headers=H, json=body)
    assert changed.status_code == 200 and changed.json()["revision"] == 2
    assert (await client.post(path, headers=H, json=body)).status_code == 409
    invalid = {"expected_revision": 2, "policy": {"groups": [{"terms": ["only"]}]}}
    assert (await client.post(path, headers=H, json=invalid)).status_code == 422
    assert EquivalenceManager(Store(config.personal_data_dir)).settings()["revision"] == 2


def test_a_term_is_matched_as_whole_words_in_order(tmp_path):
    equivalents = Equivalents(policy([["New York", "纽约"], ["e-mail", "邮件"], ["in", "里"]]))
    assert equivalents.expand("Moved to New York", RECORD_MATCHING).endswith(" 纽约")
    assert equivalents.expand("Visited a new park in York", RECORD_MATCHING) == (
        "Visited a new park in York"
    )
    assert equivalents.expand("York has new parks", RECORD_MATCHING) == "York has new parks"
    assert equivalents.expand("Answers e-mail daily", RECORD_MATCHING).endswith(" 邮件")
    # A framing word alone names nothing.
    assert equivalents.expand("Lives in Berlin", RECORD_MATCHING) == "Lives in Berlin"
    store = Store(str(tmp_path))
    item = store.add(Entry(key="notes.trip", content="Visited a new park in York"))
    store.confirm(item["id"], [], item["revision"])
    EquivalenceManager(store).configure(policy([["New York", "纽约"]]), 1)
    assert status(store, "Which park did I visit in 纽约?") == "unknown"
    assert store.chat_recall("Did I visit a park in 纽约?").matches == ()


def test_a_term_that_words_would_change_is_refused():
    # "C++" would be matched as the word "C", and "I/O" as "I" and "O".
    for term in ["C++", "I/O", "C#", "a.b", "x@y"]:
        with pytest.raises(ValidationError):
            TermEquivalence(terms=[term, "other"])
    assert TermEquivalence(terms=["e-mail", "O'Brien", "Café"]).terms == [
        "e-mail",
        "O'Brien",
        "Café",
    ]

"""What private chat says locally: dated records, several matches and uncertain records."""

import pytest

from app.chat_recall import ChatMemoryMatch
from app.knowledge import Document, Match
from app.memory import Entry, Store
from app.personal import _NO_PRIVATE_ANSWER, _uncertain_answer

BASE = "/api/v1/personal"
HEADERS = {"Authorization": "Bearer " + "t" * 40}


def add(db, key, value, **metadata):
    item = db.add(Entry(key=key, content=value, **metadata))
    db.confirm(item["id"], [])
    return item


@pytest.fixture
def chat(personal):
    client, config = personal

    async def post(question, **options):
        response = await client.post(
            BASE + "/chat", headers=HEADERS, json={"question": question, **options}
        )
        assert response.status_code == 200, response.text
        return response.json()

    return Store(config.personal_data_dir), post


@pytest.fixture
def no_provider(configured_private_provider, monkeypatch):
    import app.provider as provider

    async def unexpected(**_kwargs):
        pytest.fail("This question must be answered locally")

    monkeypatch.setattr(provider, "request_completion", unexpected)


async def test_private_chat_names_matching_records_that_are_not_established_fact(chat, no_provider):
    db, post = chat
    add(db, "identity.city", "Lives in Berlin")
    add(db, "identity.birthplace", "Born in Porto", belief="disputed")
    add(db, "identity.language", "Probably prefers Rust", belief="inferred")
    add(
        db,
        "identity.employer",
        "Worked at Harbor Labs",
        valid_from="2020-01-01T00:00:00Z",
        valid_until="2024-01-01T00:00:00Z",
    )
    add(db, "identity.health", "Peanut allergy", belief="disputed", sensitivity="sensitive")
    add(db, "identity.origin", "出生在波尔图", belief="disputed")

    born = await post("Where was I born?", allow_provider=True)
    assert born["mode"] == "extractive" and born["sources"] == []
    assert born["answer"] == (
        "I have no confirmed answer. What matches is not established fact:\n"
        "identity.birthplace [disputed]: Born in Porto"
    )
    assert [(item["excerpt"], item["belief"]) for item in born["uncertain"]] == [
        ("identity.birthplace: Born in Porto", "disputed")
    ]
    for question, line in {
        "What language do I prefer?": "identity.language [inferred]: Probably prefers Rust",
        "Where did I work?": "identity.employer [outdated]: Worked at Harbor Labs",
    }.items():
        assert line in (await post(question, allow_provider=True))["answer"]
    chinese = await post("我出生在波尔图吗？")
    assert chinese["answer"].startswith("没有已确认的答案。")
    assert "identity.origin [disputed]: 出生在波尔图" in chinese["answer"]

    # A confirmed answer is unchanged, and a sensitive record needs the per-request opt-in.
    known = await post("Where do I live?")
    assert known["answer"] == "identity.city: Lives in Berlin" and "uncertain" not in known
    hidden = await post("Do I have a peanut allergy?")
    assert "Peanut" not in str(hidden) and hidden["answer"] == _NO_PRIVATE_ANSWER
    shown = await post("Do I have a peanut allergy?", allow_sensitive=True)
    assert "identity.health [disputed]: Peanut allergy" in shown["answer"]
    # With durable memory withheld for the request, nothing about it is said.
    withheld = await post("Where was I born?", use_memory=False)
    assert "Porto" not in str(withheld) and "uncertain" not in withheld


def test_uncertain_records_follow_a_document_answer_without_replacing_it():
    doubted = [
        ChatMemoryMatch(
            Document("identity.birthplace", "memory/abc", "identity.birthplace: Born in Porto"),
            "identity.birthplace: Born in Porto",
            1.0,
            "lexical",
            2,
            "disputed",
        )
    ]
    page = Match(Document("Notes", "private/knowledge/notes.md", "..."), "Born by the sea.", 1.0)
    assert _uncertain_answer(doubted, [page], "Where was I born?") == (
        "Born by the sea.\n\nNot used, because it is not established fact:\n"
        "identity.birthplace [disputed]: Born in Porto"
    )
    assert "因此没有使用" in _uncertain_answer(doubted, [page], "我出生在哪里？")


async def test_private_chat_answers_time_questions_from_dated_records(chat, no_provider):
    db, post = chat
    add(
        db,
        "events.demo",
        "Finished the first demo",
        kind="event",
        occurred_at="2026-11-02T09:00:00Z",
    )
    add(
        db,
        "events.launch",
        "Launched the trail beta",
        kind="event",
        occurred_at="2026-10-01T09:00:00Z",
    )
    add(db, "events.race", "Ran the Lisbon race", kind="event", occurred_at="2025-10-12T09:00:00Z")
    add(db, "events.talk", "Presented offline maps", kind="event")
    # Chat reads a record that names no subject as the owner's, whatever its key.
    add(db, "trip", "Flew to Porto", kind="event", occurred_at="2024-03-02T09:00:00Z")

    launch = await post("When did I launch the beta?", allow_provider=True)
    assert launch["personal"] == {"intent": "timeline", "status": "known"}
    assert launch["mode"] == "extractive"
    assert "2026-10-01T09:00:00+00:00 (Launched the trail beta)" in launch["answer"]
    assert "2026-11-02" not in str(launch)
    assert "2025-10-12T09:00:00+00:00" in (await post("When did I run the Lisbon race?"))["answer"]
    assert "2024-03-02T09:00:00+00:00" in (await post("When did I fly to Porto?"))["answer"]
    year = await post("What happened in 2025?", allow_provider=True)
    assert "events.race: Ran the Lisbon race (2025-10-12T09:00:00+00:00)" in year["answer"]
    assert "events.demo" not in year["answer"]
    listed = (await post("What is my timeline?"))["answer"].splitlines()[1:]
    assert [line.split(":")[0] for line in listed] == [
        "events.demo",
        "events.launch",
        "events.race",
        "trip",
        "events.talk",
    ]
    undated = await post("When did I present offline maps?", allow_provider=True)
    assert undated["personal"]["status"] == "unknown" and "no declared date" in undated["answer"]


async def test_a_time_question_about_no_record_stays_an_ordinary_chat_question(
    chat, configured_private_provider, monkeypatch
):
    import app.provider as provider

    db, post = chat
    add(
        db,
        "events.demo",
        "Finished the first demo",
        kind="event",
        occurred_at="2026-11-02T09:00:00Z",
    )
    local = await post("When did I buy a bicycle?")
    assert "personal" not in local and local["answer"] == _NO_PRIVATE_ANSWER
    assert "2026-11-02" not in str(local)

    asked = []

    async def answer(**kwargs):
        asked.append(kwargs["messages"])
        return "The supplied context does not say."

    monkeypatch.setattr(provider, "request_completion", answer)
    delegated = await post("When did the Roman Empire fall?", allow_provider=True)
    assert delegated["mode"] == "openai-compatible" and len(asked) == 1
    assert "Finished the first demo" not in str(asked)


async def test_private_chat_lists_every_matching_memory_record_with_its_date(chat):
    db, post = chat
    add(db, "projects.trail", "Building a trail map app")
    add(db, "projects.weather", "Maintaining a weather notes app")
    add(
        db,
        "decisions.storage",
        "Chose SQLite because local comes first",
        kind="decision",
        occurred_at="2026-09-15T09:00:00Z",
    )
    for index in range(6):
        add(db, f"profile.book{index}", f"Read fictional novel number {index}")

    apps = await post("Tell me about my app")
    assert sorted(apps["answer"].splitlines()) == [
        "projects.trail: Building a trail map app",
        "projects.weather: Maintaining a weather notes app",
    ]
    assert len(apps["sources"]) == 2
    decided = await post("What did I decide about storage?")
    assert decided["answer"] == (
        "decisions.storage: Chose SQLite because local comes first (2026-09-15T09:00:00+00:00)"
    )
    # The excerpt a provider or the source list receives is the record itself.
    assert (
        decided["sources"][0]["excerpt"]
        == "decisions.storage: Chose SQLite because local comes first"
    )
    novels = (await post("Which fictional novel did I read?"))["answer"].splitlines()
    assert len(novels) == 6 and novels[-1] == "(+1)"
    assert (await post("Do I own a boat?"))["answer"] == _NO_PRIVATE_ANSWER
    without = await post("Do I own a boat?", use_memory=False)
    assert without["answer"].endswith("in the configured knowledge files.")
    assert "confirmed memories" not in without["answer"]


async def test_private_chat_states_reviewed_relationships_locally(chat, no_provider):
    from app.identity import IdentityStore
    from app.memory_models import EntityInput, RelationshipInput

    db, post = chat
    identity = IdentityStore(db)

    def entity(kind, name, **options):
        item = identity.add(EntityInput(kind=kind, name=name, **options))
        identity.confirm(item["id"], 1)
        return item

    alex = entity("person", "Alex Example")
    identity.bind_owner(alex["id"])
    maya = entity("person", "Maya Example", aliases=["Maya"])
    orchid = entity("project", "Orchid Demo", aliases=["Orchid"])
    clinic = entity("organization", "Fictional Clinic", sensitivity="sensitive")

    def relate(source, predicate, target, key, note):
        evidence = add(db, key, note, entity_id=source["id"])
        edge = identity.relate(
            RelationshipInput(
                from_entity_id=source["id"],
                to_entity_id=target["id"],
                predicate=predicate,
                evidence_id=evidence["id"],
            )
        )
        identity.confirm(edge["id"], 1, relationship=True)
        return evidence

    relate(alex, "works_on", orchid, "project.role", "Builds the retrieval layer")
    mentoring = relate(maya, "mentors", alex, "team.mentor", "Mentors on systems design")
    relate(alex, "attends", clinic, "health.visits", "Monthly visits")

    mentor = await post("Who mentors me?", allow_provider=True)
    assert mentor["mode"] == "extractive"
    assert mentor["personal"] == {"intent": "recall", "status": "known"}
    assert "Maya Example — mentors → Alex Example" in mentor["answer"]
    assert mentor["sources"] and "Orchid" not in mentor["answer"]
    projects = await post("What are my projects?", allow_provider=True)
    assert "Alex Example — works_on → Orchid Demo" in projects["answer"]
    assert "mentors" not in projects["answer"]
    between = await post("What is my relationship with Maya?", allow_provider=True)
    assert "Maya Example — mentors → Alex Example" in between["answer"]
    # A sensitive end needs the per-request opt-in.
    assert "Clinic" not in str(await post("What do I attend?"))
    opted = await post("What do I attend?", allow_sensitive=True)
    assert "Alex Example — attends → Fictional Clinic" in opted["answer"]
    # Evidence that changed after review no longer supports the relationship.
    db.edit(mentoring["id"], Entry(key="team.mentor", content="No longer mentoring"), 2)
    assert "mentors →" not in str(await post("Who mentors me?"))


async def test_a_chat_question_no_relationship_answers_stays_an_ordinary_question(
    chat, monkeypatch
):
    from app.personal_agent import PersonalAgent

    db, post = chat
    # With no reviewed relationship, chat does not run a second retrieval at all.
    monkeypatch.setattr(PersonalAgent, "ask", lambda *_: pytest.fail("not needed"))
    add(db, "identity.city", "Lives in Berlin")
    for question in ("Who mentors me?", "What are my projects?", "Where do I live?"):
        reply = await post(question)
        assert "personal" not in reply, question
    assert "Lives in Berlin" in (await post("Where do I live?"))["answer"]


async def test_chat_relationship_answers_carry_no_other_records(chat, no_provider):
    from app.identity import IdentityStore
    from app.memory_models import EntityInput, RelationshipInput

    db, post = chat
    identity = IdentityStore(db)

    def entity(kind, name, **options):
        item = identity.add(EntityInput(kind=kind, name=name, **options))
        identity.confirm(item["id"], 1)
        return item

    alex = entity("person", "Alex Example")
    identity.bind_owner(alex["id"])
    sam = entity("person", "Sam Example", aliases=["Sam"])
    orchid = entity("project", "Orchid Demo", aliases=["Orchid"])
    cedar = entity("project", "Cedar Notes", aliases=["Cedar"])
    role = add(db, "team.role", "Sam works on Orchid design", entity_id=sam["id"])
    add(db, "work.notes", "Sam asked to work fewer hours", entity_id=sam["id"])
    edge = identity.relate(
        RelationshipInput(
            from_entity_id=sam["id"],
            to_entity_id=orchid["id"],
            predicate="works_on",
            evidence_id=role["id"],
        )
    )
    identity.confirm(edge["id"], 1, relationship=True)

    reply = await post("Does Sam work on Orchid?", allow_provider=True)
    assert "Sam Example — works_on → Orchid Demo" in reply["answer"]
    # The owner's own matching record stays; chat reads those.
    add(db, "projects.side", "Building a fictional garden planner")
    own = add(db, "project.role", "Builds the retrieval layer", entity_id=alex["id"])
    mine = identity.relate(
        RelationshipInput(
            from_entity_id=alex["id"],
            to_entity_id=orchid["id"],
            predicate="works_on",
            evidence_id=own["id"],
        )
    )
    identity.confirm(mine["id"], 1, relationship=True)
    projects = await post("What are my projects?", allow_provider=True)
    assert "garden planner" in projects["answer"]
    assert "Alex Example — works_on → Orchid Demo" in projects["answer"]
    # Records about someone else are outside what chat reads, even when they match.
    assert "fewer hours" not in str(reply) and "Orchid design" not in str(reply)
    # A chat scoped to another project keeps to that project.
    scoped = await post("Who works on Orchid?", project_id=cedar["id"])
    assert "personal" not in scoped and "works_on" not in str(scoped)

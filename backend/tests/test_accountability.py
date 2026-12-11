import pytest

from app.accountability import ACCOUNTABILITY, route
from app.accountability import _source as describe_source
from app.identity import IdentityStore
from app.learning import LearningPipeline
from app.memory import Entry, Store
from app.memory_models import EntityInput, IngestionInput, SourceInput
from app.personal_agent import ClaimVerifier, PersonalAgent
from app.retrieval import PersonalRetriever, evidence, route_intent
from app.retrieval_models import AskRequest, PersonalAnswer

BASE = "/api/v1/personal"
HEADERS = {"Authorization": "Bearer " + "t" * 40}


def add(db, key, value, *, confirm=True, **metadata):
    item = db.add(Entry(key=key, content=value, **metadata))
    if confirm:
        db.confirm(item["id"], [])
    return item


@pytest.fixture
def twin(tmp_path):
    db = Store(str(tmp_path / "workspace"))
    retriever = PersonalRetriever(db)
    agent = PersonalAgent(retriever)

    def ask(question, **options):
        return agent.ask(AskRequest(question=question, **options))

    return db, retriever, ask


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Where did that come from?", ("provenance", None)),
        ("Where does my current project come from?", ("provenance", "my current project")),
        ("How do you know my name?", ("provenance", "my name")),
        ("What is the source of my deadline?", ("provenance", "my deadline")),
        ("When did it change?", ("changes", None)),
        ("When did my role change?", ("changes", "my role")),
        ("When was my address last updated?", ("changes", "my address")),
        ("What was my role before?", ("changes", "my role")),
        ("What are you uncertain about?", ("uncertainty", None)),
        ("How sure are you about my birthplace?", ("uncertainty", "my birthplace")),
        ("Which memories are disputed?", ("uncertainty", None)),
        ("Why did you answer this way?", ("explanation", None)),
        ("Why did you say I live in Berlin?", ("explanation", "i live in berlin")),
        ("Can I correct or delete it?", ("control", None)),
        ("How do I correct my name?", ("control", "my name")),
        ("我可以更正或删除它吗？", ("control", None)),
        ("我的名字是从哪里来的？", ("provenance", "我的名字")),
        ("我的项目什么时候改的？", ("changes", "我的项目")),
        ("你不确定什么？", ("uncertainty", None)),
        ("为什么说我住在柏林？", ("explanation", "我住在柏林")),
    ],
)
def test_accountability_questions_route_with_their_topic(question, expected):
    assert route(question) == expected
    assert route_intent(AskRequest(question=question)) == expected[0]


@pytest.mark.parametrize(
    "question",
    [
        # Questions about the owner or the world, which only resemble the ones above.
        "Where do I come from?",
        "Where did I go to school?",
        "When did I change jobs?",
        "What did I change in the plan?",
        "Why did I choose SQLite?",
        "How did I decide on storage?",
        "Can I delete the staging database?",
        "Should I delete my old notes?",
        "Forget my birthplace",
        "我什么时候完成了演示？",
    ],
)
def test_similar_questions_keep_their_ordinary_route(question):
    assert route(question) is None
    assert route_intent(AskRequest(question=question)) not in ACCOUNTABILITY


def test_provenance_names_manual_chat_restored_and_learned_sources(twin):
    db, _, ask = twin
    add(db, "identity.name", "Alex Example")
    pipeline = LearningPipeline(db)
    source = pipeline.register(SourceInput(kind="document", name="Trail journal"))
    pipeline.approve(source["id"], expected_revision=source["revision"])
    pipeline.ingest(source["id"], IngestionInput(content="fact identity.city: Lisbon"))
    learned = next(item for item in db.entries() if item["key"] == "identity.city")
    db.confirm(learned["id"], [])

    name = ask("Where does my name come from?")
    assert name.intent == "provenance" and name.status == "known"
    assert "entered by you directly" in name.answer and "first recorded" in name.answer
    assert [claim.verdict for claim in name.claims] == ["verified"]

    city = ask("How do you know my city?")
    assert 'learned from the approved document source "Trail journal"' in city.answer
    assert source["id"] in city.answer

    everything = ask("Where did that come from?")
    assert "Alex Example" in everything.answer and "Lisbon" in everything.answer
    assert ask("我的名字是从哪里来的？").answer.count("由你直接录入") == 1


def test_changes_report_replaced_records_and_edited_revisions(twin):
    db, _, ask = twin
    old = add(db, "projects.current", "Building a weather notes app")
    new = db.add(Entry(key="projects.current", content="Building a trail map app"))
    db.confirm(new["id"], [old["id"]])
    role = add(db, "identity.role", "Engineer")
    db.edit(role["id"], Entry(key="identity.role", content="Staff engineer"), 2)
    db.confirm(role["id"], [], 3)
    add(db, "identity.name", "Alex Example")

    project = ask("When did my current project change?")
    assert project.intent == "changes" and project.status == "known"
    assert "replaced the earlier record: Building a weather notes app" in project.answer
    # The current value is the only claim; an earlier value is context, never a current fact.
    assert [claim.claim.value for claim in project.claims] == ["Building a trail map app"]
    earlier = [item for item in project.evidence if item.purpose == "context"]
    assert [(item.value, item.belief) for item in earlier] == [
        ("Building a weather notes app", "outdated")
    ]

    edited = ask("When did my role change?")
    assert "confirmed by you (revision 2): Engineer" in edited.answer
    assert "edited, pending review again (revision 3)" in edited.answer

    # Asked about everything, only the records that changed are listed.
    overall = ask("When did it change?")
    assert "Alex Example" not in overall.answer
    assert "1 other record(s) have not changed" in overall.answer
    unchanged = ask("Has my name changed?")
    assert "None of these records has changed" in unchanged.answer
    assert "Alex Example" in unchanged.answer


def test_uncertainty_lists_every_uncertain_record_and_counts_candidates(twin):
    db, _, ask = twin
    empty = ask("What are you uncertain about?")
    assert empty.status == "unknown" and "no confirmed records yet" in empty.answer

    add(db, "identity.name", "Alex Example")
    settled = ask("What are you uncertain about?")
    assert settled.status == "known" and settled.claims == []
    assert "No confirmed record is currently marked" in settled.answer

    identity = IdentityStore(db)
    maya = identity.add(EntityInput(kind="person", name="Maya Example"))
    identity.confirm(maya["id"], 1)
    add(db, "identity.birthplace", "Born in Porto", belief="disputed")
    add(db, "team.role", "Probably leads design", belief="inferred", entity_id=maya["id"])
    add(db, "identity.language", "Rust", confidence=0.4)
    add(db, "identity.nickname", "Lex", confirm=False)

    answer = ask("What are you uncertain about?")
    assert answer.intent == "uncertainty" and answer.status == "partial"
    assert [claim.claim.value for claim in answer.claims] == [
        "Born in Porto",
        "Probably leads design",
        "Rust",
    ]
    assert "[disputed]" in answer.answer and "[confidence 0.40]" in answer.answer
    assert "Alex Example" not in answer.answer and "Lex" not in answer.model_dump_json()
    assert "1 candidate(s) await your review" in answer.answer

    scoped = ask("How sure are you about my birthplace?")
    assert scoped.status == "disputed"
    assert [claim.claim.value for claim in scoped.claims] == ["Born in Porto"]
    sure = ask("How sure are you about my name?")
    assert sure.status == "known" and sure.claims == []


def test_uncertainty_reports_values_that_conflict_without_a_declared_dispute(twin):
    db, _, ask = twin
    add(db, "identity.name", "Alex Example")
    add(db, "profile.name", "Alexis Example")
    answer = ask("What are you uncertain about?")
    assert answer.status == "disputed"
    assert {claim.claim.value for claim in answer.claims} == {"Alex Example", "Alexis Example"}


def test_explanation_states_the_reading_the_reasons_and_what_was_left_out(twin):
    db, _, ask = twin
    add(db, "identity.name", "Alex Example")
    add(db, "identity.nickname", "Lex", confirm=False)
    answer = ask("Why did you say my name is Alex Example?")
    assert answer.intent == "explanation" and answer.status == "known"
    assert "no model wrote them" in answer.answer
    assert "the question names this field" in answer.answer
    assert "Not used: 1 pending candidate(s), 0 superseded record(s)" in answer.answer
    assert "个人档案" in ask("你为什么这样回答？").answer


def test_control_gives_exact_commands_and_never_changes_a_record(twin):
    db, _, ask = twin
    name = add(db, "identity.name", "Alex Example")
    before = db.export()
    answer = ask("How do I correct my name?")
    assert answer.intent == "control" and answer.status == "known"
    assert f"agent-me memory edit {name['id']} --expected-revision 2" in answer.answer
    assert f"agent-me memory delete {name['id']} --yes" in answer.answer
    assert "asking a question never changes a record" in answer.answer
    assert ask("Can you forget that?").intent == "control"
    after = db.export()
    assert before["entries"] == after["entries"] and before["revisions"] == after["revisions"]

    # A whole profile gets one template instead of two commands per record.
    for index in range(4):
        add(db, f"identity.detail{index}", f"Detail {index}")
    listing = ask("Can I correct or delete it?")
    assert listing.answer.count("agent-me memory edit") == 1
    assert "agent-me memory edit <id> --expected-revision <revision>" in listing.answer


def test_accountability_never_reveals_pending_deleted_or_unapproved_sensitive_values(twin):
    db, _, ask = twin
    add(db, "identity.name", "Alex Example")
    add(db, "identity.health", "Peanut allergy", sensitivity="sensitive", belief="inferred")
    add(db, "identity.nickname", "Lex", confirm=False)
    removed = add(db, "identity.city", "Lisbon")
    db.delete(removed["id"])
    secret_old = add(db, "identity.clinic", "Harbor Clinic", sensitivity="sensitive")
    replacement = db.add(Entry(key="identity.clinic", content="Uses a local clinic"))
    db.confirm(replacement["id"], [secret_old["id"]])

    questions = [
        "Where did that come from?",
        "When did it change?",
        "What are you uncertain about?",
        "Why did you answer this way?",
        "Can I correct or delete it?",
        "When did my clinic change?",
        "Where did my city come from?",
        "Where did my nickname come from?",
    ]
    for question in questions:
        dumped = ask(question).model_dump_json()
        for private in ("Peanut allergy", "Lex", "Lisbon", "Harbor Clinic"):
            assert private not in dumped, (question, private)
    assert ask("Where did my city come from?").status == "unknown"

    allowed = ask("What are you uncertain about?", allow_sensitive=True)
    assert [claim.claim.value for claim in allowed.claims] == ["Peanut allergy"]
    history = ask("When did my clinic change?", allow_sensitive=True)
    assert "replaced the earlier record: Harbor Clinic" in history.answer


def test_source_description_withholds_a_sensitive_source_name_until_allowed(twin):
    db, _, _ = twin
    pipeline = LearningPipeline(db)
    source = pipeline.register(
        SourceInput(kind="document", name="Clinic letter", sensitivity="sensitive")
    )
    item = evidence(
        kind="memory_value",
        path="memory/example@2",
        revision=2,
        field="identity.city",
        value="Lisbon",
        source=f"source:{source['id']}",
        belief="known",
        sensitivity="private",
        score=1.0,
        reasons=["lexical"],
    )
    withheld = describe_source(db, item, False, False)
    assert "Clinic letter" not in withheld and "name withheld" in withheld
    assert "Clinic letter" in describe_source(db, item, True, False)
    gone = item.model_copy(update={"source": "source:missing"})
    assert "has since been removed" in describe_source(db, gone, True, False)
    assert "已删除的学习来源" in describe_source(db, gone, True, True)


def test_claims_verify_against_the_same_accountability_retrieval(twin):
    db, retriever, ask = twin
    name = add(db, "identity.name", "Alex Example")
    request = AskRequest(question="Where does my name come from?")
    answer = ask(request.question)
    verifier = ClaimVerifier(retriever)
    claims = [claim.claim for claim in answer.claims]
    assert [item.verdict for item in verifier.verify(request, claims)] == ["verified"]
    db.edit(name["id"], Entry(key="identity.name", content="Alexis Example"), 2)
    assert [item.verdict for item in verifier.verify(request, claims)] == ["unsupported"]
    assert ask(request.question).status == "unknown"


def test_explicit_intent_scope_and_ambiguity_are_respected(twin):
    db, _, ask = twin
    identity = IdentityStore(db)
    for name in ("Maya Example", "Maya Sample"):
        person = identity.add(EntityInput(kind="person", name=name, aliases=["Maya"]))
        identity.confirm(person["id"], 1)
        add(db, "team.role", f"{name} leads design", entity_id=person["id"])
    ambiguous = ask("How do you know Maya?")
    assert ambiguous.status == "ambiguous" and ambiguous.claims == []
    assert "ambiguous" in ambiguous.answer

    unclear = ask("my role in 2023 and in 2024", intent="changes")
    assert unclear.intent == "changes" and "time range is ambiguous" in unclear.answer

    chosen = ask("my role", intent="provenance", entity_alias="Maya Example")
    assert chosen.intent == "provenance" and "Maya Example leads design" in chosen.answer
    assert "Maya Sample" not in chosen.answer


async def test_accountability_answers_over_the_private_api(personal):
    client, config = personal
    db = Store(config.personal_data_dir)
    add(db, "identity.name", "Alex Example")
    add(db, "identity.birthplace", "Born in Porto", belief="disputed")
    payload = {"question": "What are you uncertain about?"}
    assert (await client.post(BASE + "/ask", json=payload)).status_code == 401
    response = await client.post(BASE + "/ask", headers=HEADERS, json=payload)
    answer = PersonalAnswer.model_validate(response.json())
    assert answer.intent == "uncertainty" and answer.status == "disputed"
    assert "Born in Porto" in answer.answer and "Alex Example" not in answer.answer
    explicit = await client.post(
        BASE + "/ask", headers=HEADERS, json={"question": "my name", "intent": "control"}
    )
    assert "agent-me memory delete" in explicit.json()["answer"]
    retrieved = await client.post(BASE + "/retrieve", headers=HEADERS, json=payload)
    assert retrieved.json()["intent"] == "uncertainty"
    assert retrieved.json()["evidence"][0]["id"] == answer.claims[0].claim.evidence_id


async def test_private_chat_answers_accountability_questions_locally(
    personal, configured_private_provider, monkeypatch
):
    import app.provider as provider

    client, config = personal
    db = Store(config.personal_data_dir)
    add(db, "identity.name", "Alex Example")
    add(db, "identity.birthplace", "Born in Porto", belief="disputed")
    add(db, "identity.health", "Peanut allergy", sensitivity="sensitive", belief="inferred")

    async def unexpected(**_kwargs):
        pytest.fail("Accountability questions must never reach a provider")

    monkeypatch.setattr(provider, "request_completion", unexpected)

    async def chat(question, **options):
        response = await client.post(
            BASE + "/chat", headers=HEADERS, json={"question": question, **options}
        )
        assert response.status_code == 200, response.text
        return response.json()

    profile = await chat("What do you know about me?", allow_provider=True)
    assert profile["mode"] == "extractive" and "Alex Example" in profile["answer"]
    assert profile["accountability"] == {"intent": "profile", "status": "partial"}
    assert any(source["excerpt"] == "identity.name: Alex Example" for source in profile["sources"])

    expected = {
        "Where did that come from?": ("provenance", "entered by you directly"),
        "When did it change?": ("changes", "None of these records has changed"),
        "What are you uncertain about?": ("uncertainty", "Born in Porto"),
        "Why did you answer this way?": ("explanation", "no model wrote them"),
        "Can I correct or delete it?": ("control", "agent-me memory delete"),
    }
    for question, (intent, text) in expected.items():
        result = await chat(question, allow_provider=True)
        assert result["accountability"]["intent"] == intent and text in result["answer"]
        assert "Peanut allergy" not in str(result)

    allowed = await chat("What are you uncertain about?", allow_sensitive=True)
    assert "Peanut allergy" in allowed["answer"]
    # With durable memory withheld for the request, chat does not describe it either.
    withheld = await chat("What are you uncertain about?", use_memory=False)
    assert "accountability" not in withheld and "Born in Porto" not in withheld["answer"]
    # The exchange is stored for display like any other turn.
    turns = (await client.get(BASE + "/history", headers=HEADERS)).json()
    assert any("entered by you directly" in turn["content"] for turn in turns)


async def test_private_chat_describes_records_within_chat_read_scope(personal, monkeypatch):
    client, config = personal
    db = Store(config.personal_data_dir)
    identity = IdentityStore(db)
    maya = identity.add(EntityInput(kind="person", name="Maya Example"))
    identity.confirm(maya["id"], 1)
    # Chat reads a record that names no subject as the owner's, whatever its key.
    add(db, "employer", "I work at Northwind Labs")
    add(db, "team.role", "Maya leads design", entity_id=maya["id"])

    async def post(path, question):
        response = await client.post(BASE + path, headers=HEADERS, json={"question": question})
        assert response.status_code == 200, response.text
        return response.json()

    chat = await post("/chat", "What do you know about me?")
    assert "employer: I work at Northwind Labs" in chat["answer"]
    assert "not linked to you" not in chat["answer"] and "Maya leads design" not in chat["answer"]
    source = await post("/chat", "Where does my employer come from?")
    assert "entered by you directly" in source["answer"]
    # The stricter ask path still does not assume the record describes the owner.
    asked = await post("/ask", "What do you know about me?")
    assert asked["status"] == "unknown" and asked["unlinked"] == ["employer"]

    # A closed field keeps its exact lookup even where a route would also match.
    import app.chat_recall as chat_recall

    name = next(field for field in chat_recall._FIELDS if field.name == "name")
    monkeypatch.setitem(chat_recall._BY_PHRASE, "who am i", name)
    add(db, "identity.name", "Alex Example")
    closed = await post("/chat", "Who am I?")
    assert closed["recall"] == {"field": "name", "status": "available"}
    assert "accountability" not in closed and closed["answer"] == "identity.name: Alex Example"

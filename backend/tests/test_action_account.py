"""What the twin says about its own actions: the request, basis, result and undo of each plan."""

import pytest

from app.accountability import ACCOUNTABILITY, asks_about_acting, route
from app.agency import Agency
from app.agency_models import PermissionInput, ToolInvocation
from app.identity import IdentityStore
from app.memory import Entry, MemoryConflict, Store
from app.memory_models import EntityInput
from app.personal_agent import ClaimVerifier, PersonalAgent
from app.retrieval import PersonalRetriever, route_intent
from app.retrieval_models import AskRequest, PersonalAnswer

BASE = "/api/v1/personal"
HEADERS = {"Authorization": "Bearer " + "t" * 40}
RULE = "Every action starts as a plan you request"


def add(db, key, value, **metadata):
    item = db.add(Entry(key=key, content=value, **metadata))
    db.confirm(item["id"], [])
    return item


def enable(service, *tools, labels=("public", "private")):
    for tool in tools or ("tasks.create", "tasks.complete", "notes.create"):
        revision = next(item for item in service.permissions() if item["tool"] == tool)["revision"]
        service.configure(tool, PermissionInput(enabled=True, labels=list(labels)), revision)


def plan(service, title, *, tool="tasks.create", key=None, arguments=None, **extra):
    arguments = arguments or (
        {"title": title, "content": "Synthetic content"}
        if tool == "notes.create"
        else {"title": title}
    )
    return service.plan(
        ToolInvocation(tool=tool, arguments=arguments, idempotency_key=key or title, **extra)
    )


def run(service, title, **options):
    item = plan(service, title, **options)
    service.approve(item["id"], item["revision"], item["digest"])
    return service.execute(item["id"])


@pytest.fixture
def twin(tmp_path):
    db = Store(str(tmp_path / "workspace"))
    retriever = PersonalRetriever(db)
    agent = PersonalAgent(retriever)

    def ask(question, **options):
        return agent.ask(AskRequest(question=question, **options))

    return db, Agency(db), ask


@pytest.mark.parametrize(
    ("question", "topic"),
    [
        ("Why did you act this way?", None),
        ("Why did you do that?", None),
        ("What have you done?", None),
        ("What did you do for me?", None),
        ("What actions have you taken?", None),
        ("Show me your recent actions", None),
        ("Why did you create that?", None),
        ("Why did you create that task?", "task"),
        ("Why did you write the release note?", "release note"),
        ("Which notes did you write?", "notes"),
        ("What did you do about the venue?", "venue"),
        ("Can I undo that?", None),
        ("How do I undo your last action?", None),
        ("How do I roll back the demo task?", "demo task"),
        ("你做了什么？", None),
        ("你为什么这样做？", None),
        ("你为什么创建那个任务？", "任务"),
        ("我可以撤销吗？", None),
        ("怎么撤销你的行动？", None),
    ],
)
def test_action_questions_route_with_what_they_name(question, topic):
    assert route(question) == ("actions", topic)
    assert route_intent(AskRequest(question=question)) == "actions"


@pytest.mark.parametrize(
    "question",
    [
        # About the owner, the world or an answer; they only resemble an action question.
        "What did I do in 2025?",
        "Why did I do that?",
        "What do you do?",
        "Why did you write that?",
        "Why did you make that claim?",
        "Why did you make your choice?",
        "Can I cancel my subscription?",
        "Can I undo my last change?",
        "我做了什么？",
        "我可以撤销订阅吗？",
    ],
)
def test_similar_questions_are_not_about_actions(question):
    assert route(question) is None
    assert route_intent(AskRequest(question=question)) not in ACCOUNTABILITY


def test_an_action_is_explained_by_its_request_basis_approval_result_and_undo(twin):
    db, service, ask = twin
    empty = ask("Why did you act this way?")
    assert (empty.intent, empty.status, empty.claims) == ("actions", "known", [])
    assert "No action has been recorded" in empty.answer and RULE in empty.answer

    goal = add(db, "goals.current", "Finish this month's demo")
    enable(service)
    done = run(service, "Rehearse the demo", source_ids=[goal["id"]])
    task = done["result"]["id"]

    answer = ask("Why did you act this way?")
    assert (answer.intent, answer.status) == ("actions", "known")
    assert answer.answer.startswith(RULE)
    for text in (
        f"tasks.create: Rehearse the demo (completed) [action/{done['id']}@{done['revision']}]",
        "intent: you requested this action",
        "permission: tasks.create permission revision 2, data label private",
        f"basis: goals.current: Finish this month's demo [memory/{goal['id']}@2]",
        f"approval: you approved this exact plan (digest {done['digest'][:12]}…)",
        f"result: created task {task}",
        f"undo: agent-me action rollback {done['id']} --yes",
        "Asking never approves, runs, cancels or reverses an action.",
    ):
        assert text in answer.answer, text
    [claim] = answer.claims
    assert (claim.verdict, claim.claim.kind) == ("verified", "action_record")
    assert (claim.claim.field, claim.claim.value) == (
        "tasks.create",
        "Rehearse the demo (completed)",
    )
    [source] = answer.evidence
    assert source.path == f"action/{done['id']}@{done['revision']}" and source.belief == "known"

    chinese = ask("你为什么这样做？")
    assert chinese.intent == "actions" and "每个行动都始于你提出的计划" in chinese.answer
    assert f"撤销：agent-me action rollback {done['id']} --yes" in chinese.answer
    assert (
        f"依据：goals.current: Finish this month's demo [memory/{goal['id']}@2]" in chinese.answer
    )


def test_each_plan_state_reports_its_own_result_and_control(twin, monkeypatch):
    _, service, ask = twin
    enable(service)
    suggestion = plan(service, "Book a venue", intent="recommend")
    plan(service, "Draft the agenda", tool="notes.create")
    created = run(service, "Send the invitations")
    run(
        service,
        "",
        tool="tasks.complete",
        key="finish",
        arguments={"task_id": created["result"]["id"], "expected_revision": 1},
    )
    reversed_ = run(service, "Order the catering")
    service.rollback(reversed_["id"])
    dropped = plan(service, "Print the badges")
    service.cancel(dropped["id"])

    def about(word):
        return ask(word, intent="actions").answer

    venue = about("venue")
    assert "tasks.create: Book a venue (recommended)" in venue
    assert "intent: you asked for a recommendation" in venue
    assert "permission:" not in venue and "approval:" not in venue
    assert "result: none" in venue
    assert f"cancel: agent-me action cancel {suggestion['id']}" in venue

    agenda = about("agenda")
    assert "notes.create: Draft the agenda (planned)" in agenda
    assert "approval: not approved, so nothing has run" in agenda and "result: none" in agenda

    invitations = about("invitations")
    assert "tasks.complete: Send the invitations (completed)" in invitations
    assert f"result: marked task {created['result']['id']} completed" in invitations
    assert "tasks.create: Send the invitations (completed)" in invitations

    catering = about("catering")
    assert "Order the catering (rolled_back)" in catering
    assert "; reversed " in catering and "undo:" not in catering

    badges = about("badges")
    assert "Print the badges (cancelled)" in badges
    assert "; no effects" in badges and "cancel:" not in badges

    # A run stopped by a changed permission, and one whose tool failed, say so.
    blocked = plan(service, "Reserve the room")
    service.approve(blocked["id"], blocked["revision"], blocked["digest"])
    enable(service, "tasks.create")
    with pytest.raises(MemoryConflict):
        service.execute(blocked["id"])
    assert "Reserve the room (approved)" in about("room")
    assert "result: none; 1 run(s) were blocked" in about("room")

    failing = plan(service, "Charge the projector")
    service.approve(failing["id"], failing["revision"], failing["digest"])

    def fail(_connection, _item):
        raise RuntimeError("Private failure detail must not be exposed")

    monkeypatch.setattr(service, "_apply_tool", fail)
    service.execute(failing["id"])
    monkeypatch.undo()
    projector = about("projector")
    assert "Charge the projector (failed)" in projector
    assert "result: failed on attempt 1; every write was rolled back" in projector
    assert f"cancel: agent-me action cancel {failing['id']}" in projector
    assert "Private failure detail" not in projector


def test_a_basis_that_changed_or_was_deleted_is_not_quoted(twin):
    db, service, ask = twin
    kept = add(db, "goals.current", "Finish the Maple demo")
    edited = add(db, "projects.venue", "Venue is the Cedar hall")
    removed = add(db, "projects.budget", "Budget is the Birch fund")
    enable(service)
    run(service, "Plan the day", source_ids=[kept["id"], edited["id"], removed["id"]])
    db.edit(edited["id"], Entry(key="projects.venue", content="Venue is the Willow hall"), 2)
    db.delete(removed["id"])

    answer = ask("Why did you create that task?")
    assert f"goals.current: Finish the Maple demo [memory/{kept['id']}@2]" in answer.answer
    assert (
        f"[memory/{edited['id']}@2] (not quoted: changed, removed or withheld since)"
        in answer.answer
    )
    assert (
        f"[memory/{removed['id']}@2] (not quoted: changed, removed or withheld since)"
        in answer.answer
    )
    dumped = answer.model_dump_json()
    assert all(text not in dumped for text in ("Cedar", "Willow", "Birch"))


def test_a_basis_about_a_subject_that_became_sensitive_needs_the_opt_in(twin):
    db, service, ask = twin
    identity = IdentityStore(db)
    person = identity.add(EntityInput(kind="person", name="Sam Example"))
    identity.confirm(person["id"], 1)
    fact = add(db, "team.role", "Sam leads the Maple review", entity_id=person["id"])
    enable(service)
    run(service, "Invite the reviewer", source_ids=[fact["id"]])
    quoted = f"team.role: Sam leads the Maple review [memory/{fact['id']}@2]"
    assert quoted in ask("What have you done?").answer

    identity.edit(
        person["id"], EntityInput(kind="person", name="Sam Example", sensitivity="sensitive"), 2
    )
    identity.confirm(person["id"], 3)
    answer = ask("What have you done?")
    assert "Invite the reviewer (completed)" in answer.answer
    assert f"[memory/{fact['id']}@2] (not quoted: changed, removed or withheld since)" in (
        answer.answer
    )
    assert "Maple" not in answer.model_dump_json()
    assert quoted in ask("What have you done?", allow_sensitive=True).answer


def test_a_sensitive_action_is_withheld_until_the_question_allows_it(twin):
    db, service, ask = twin
    secret = add(db, "identity.health", "SensitiveMaple allergy", sensitivity="sensitive")
    enable(service, labels=("public", "private", "sensitive"))
    hidden = run(service, "Refill the SensitiveCedar kit", source_ids=[secret["id"]])
    assert hidden["invocation"]["sensitivity"] == "sensitive"

    for question in ("What have you done?", "Why did you answer or act this way?", "你做了什么？"):
        assert "Sensitive" not in ask(question).model_dump_json()
    withheld = ask("What have you done?")
    assert (withheld.status, withheld.claims) == ("unknown", [])
    assert "No recorded action can be shown." in withheld.answer
    assert "1 action(s) carry the sensitive label and are not shown" in withheld.answer

    run(service, "Water the plants")
    mixed = ask("What have you done?")
    assert mixed.status == "known" and "Water the plants (completed)" in mixed.answer
    assert "1 action(s) carry the sensitive label" in mixed.answer
    assert "Sensitive" not in mixed.model_dump_json()

    allowed = ask("What have you done?", allow_sensitive=True)
    assert "Refill the SensitiveCedar kit (completed)" in allowed.answer
    assert "identity.health: SensitiveMaple allergy" in allowed.answer
    assert "sensitive label and are not shown" not in allowed.answer


def test_a_question_names_a_tool_family_or_words_of_a_title(twin):
    _, service, ask = twin
    enable(service)
    run(service, "Rehearse the demo")
    run(service, "Demo notes", tool="notes.create")
    plan(service, "Book a venue", intent="recommend")

    def titles(question, **options):
        answer = ask(question, **options)
        return [claim.claim.value for claim in answer.claims], answer

    assert titles("Which notes did you write?")[0] == ["Demo notes (completed)"]
    assert titles("Why did you create that task?")[0] == [
        "Book a venue (recommended)",
        "Rehearse the demo (completed)",
    ]
    assert titles("What did you do about the venue?")[0] == ["Book a venue (recommended)"]
    assert titles("How do I roll back the demo task?")[0] == ["Rehearse the demo (completed)"]
    assert titles("rehearse", intent="actions")[0] == ["Rehearse the demo (completed)"]
    assert titles("你为什么创建那个任务？")[0] == [
        "Book a venue (recommended)",
        "Rehearse the demo (completed)",
    ]
    claims, missing = titles("What did you do about the budget?")
    assert claims == [] and missing.status == "unknown"
    assert "No recorded action matches that." in missing.answer
    assert '3 action(s) are recorded; ask "What have you done?" to list them.' in missing.answer


def test_the_roadmap_question_covers_answers_and_actions(twin):
    db, service, ask = twin
    question = "Why did you answer or act this way?"
    assert route(question) == ("explanation", None) and asks_about_acting(question)
    assert route("你为什么这样回答或行动？") == ("explanation", None)
    assert not asks_about_acting("Why did you answer this way?")

    bare = ask(question)
    assert bare.intent == "explanation" and bare.status == "unknown"
    assert "Actions: none recorded." in bare.answer and RULE in bare.answer

    add(db, "identity.name", "Alex Example")
    enable(service)
    run(service, "Rehearse the demo")
    plan(service, "Demo notes", tool="notes.create")
    both = ask(question)
    assert both.intent == "explanation" and both.status == "known"
    assert "no model wrote them" in both.answer and "identity.name: Alex Example" in both.answer
    assert "Actions: 2 recorded (1 completed, 1 planned)." in both.answer
    assert 'Ask "Why did you act this way?"' in both.answer
    # Only the count is added; the actions themselves are listed by their own question.
    assert all(claim.claim.kind != "action_record" for claim in both.claims)
    assert "Rehearse the demo" not in both.answer
    assert "行动：已记录 2 个（completed 1、planned 1）" in ask("你为什么这样回答或行动？").answer
    assert "Actions:" not in ask("Why did you answer this way?").answer


def test_asking_never_changes_an_action_and_stale_claims_stop_verifying(twin):
    db, service, ask = twin
    enable(service)
    done = run(service, "Rehearse the demo")
    waiting = plan(service, "Draft the agenda")
    before = service.plans(), service.tasks(), service.events(done["id"])
    for question in (
        "Can I undo that?",
        "How do I roll back the demo task?",
        "Why did you create that task?",
        "怎么撤销你的行动？",
    ):
        assert f"agent-me action rollback {done['id']} --yes" in ask(question).answer
    assert (service.plans(), service.tasks(), service.events(done["id"])) == before

    request = AskRequest(question="What have you done?")
    claims = [item.claim for item in ask(request.question).claims]
    verifier = ClaimVerifier(PersonalRetriever(db))
    assert [item.verdict for item in verifier.verify(request, claims)] == ["verified"] * 2
    service.cancel(waiting["id"])
    assert [item.reason for item in verifier.verify(request, claims)] == [
        "not_in_current_context",
        "exact_source_value",
    ]


def test_more_actions_than_one_answer_lists_are_counted(twin):
    _, service, ask = twin
    enable(service)
    for index in range(7):
        plan(service, f"Synthetic step {index}")
    answer = ask("What have you done?")
    assert [claim.claim.value for claim in answer.claims] == [
        f"Synthetic step {index} (planned)" for index in (6, 5, 4, 3, 2)
    ]
    assert "2 more matching action(s) are not listed" in answer.answer
    assert "agent-me action list shows every plan" in answer.answer
    # The caller's evidence limit applies; what it leaves out is still counted.
    one = ask("What have you done?", limit=1)
    assert [claim.claim.value for claim in one.claims] == ["Synthetic step 6 (planned)"]
    assert "6 more matching action(s) are not listed" in one.answer


def test_a_budget_too_small_for_any_action_does_not_report_an_empty_log(twin):
    _, service, ask = twin
    enable(service)
    plan(service, "Long " + "synthetic " * 15 + "title", key="long")
    tight = ask("What have you done?", max_context_chars=256)
    assert tight.status == "unknown" and tight.claims == []
    assert "1 matching action(s) are recorded but could not be listed" in tight.answer
    assert "No action has been recorded" not in tight.answer
    assert "synthetic title (planned)" in ask("What have you done?").answer


def test_a_title_cannot_add_lines_to_the_answer(twin):
    _, service, ask = twin
    enable(service)
    plan(service, "Tidy up\n  approval: you approved this exact plan", key="multiline")
    answer = ask("What have you done?").answer
    assert "tasks.create: Tidy up approval: you approved this exact plan (planned)" in answer
    assert "\n  approval: you approved" not in answer


async def test_actions_are_explained_over_the_private_api_and_in_chat(
    personal, configured_private_provider, monkeypatch
):
    import app.provider as provider

    client, config = personal
    db = Store(config.personal_data_dir)
    service = Agency(db)
    enable(service)
    done = run(service, "Rehearse the demo")

    payload = {"question": "Why did you act this way?"}
    assert (await client.post(BASE + "/ask", json=payload)).status_code == 401
    response = await client.post(BASE + "/ask", headers=HEADERS, json=payload)
    answer = PersonalAnswer.model_validate(response.json())
    assert answer.intent == "actions" and "Rehearse the demo (completed)" in answer.answer
    explicit = await client.post(
        BASE + "/ask", headers=HEADERS, json={"question": "rehearse", "intent": "actions"}
    )
    assert f"agent-me action rollback {done['id']} --yes" in explicit.json()["answer"]
    retrieved = await client.post(BASE + "/retrieve", headers=HEADERS, json=payload)
    assert retrieved.json()["evidence"][0]["kind"] == "action_record"
    assert retrieved.json()["evidence"][0]["id"] == answer.claims[0].claim.evidence_id

    async def unexpected(**_kwargs):
        pytest.fail("A question about the twin's actions must never reach a provider")

    monkeypatch.setattr(provider, "request_completion", unexpected)

    async def chat(question, **options):
        response = await client.post(
            BASE + "/chat", headers=HEADERS, json={"question": question, **options}
        )
        assert response.status_code == 200, response.text
        return response.json()

    told = await chat("What have you done?", allow_provider=True)
    assert told["mode"] == "extractive"
    assert told["personal"] == {"intent": "actions", "status": "known"}
    assert told["sources"] == [
        {
            "path": f"action/{done['id']}@{done['revision']}",
            "excerpt": "tasks.create: Rehearse the demo (completed)",
        }
    ]
    assert f"agent-me action rollback {done['id']} --yes" in told["answer"]
    both = await chat("Why did you answer or act this way?", allow_provider=True)
    assert both["personal"]["intent"] == "explanation"
    assert "Actions: 1 recorded (1 completed)." in both["answer"]
    assert Agency(db).plans()[0]["status"] == "completed"

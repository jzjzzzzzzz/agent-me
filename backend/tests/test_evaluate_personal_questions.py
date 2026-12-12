import importlib.util
import json
import sys
from pathlib import Path

import pytest


def load_evaluator():
    path = Path(__file__).resolve().parents[2] / "scripts" / "evaluate_personal_questions.py"
    spec = importlib.util.spec_from_file_location("evaluate_personal_questions", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def edited_fixture(module, tmp_path, edit):
    fixture = json.loads(module.FIXTURE.read_text(encoding="utf-8"))
    edit(fixture)
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(fixture, ensure_ascii=False), encoding="utf-8")
    return path


def case(fixture, case_id):
    return next(item for item in fixture["cases"] if item["id"] == case_id)


def test_personal_question_evaluation_is_repeatable_and_passes_its_gate():
    module = load_evaluator()
    results = module.evaluate()

    assert results == module.evaluate()
    assert len(results) == 118
    assert module.gate_failures(results) == []
    # A case passes or is a recorded miss; nothing fails silently.
    assert all(
        result.passed or result.known_miss or result.phrasing == "reworded" for result in results
    )
    # No case passes by stating evidence it neither expects nor allows.
    assert not any(result.passed and result.wrong for result in results)


def test_fixture_labels_every_category_and_phrasing_and_explains_itself():
    module = load_evaluator()
    fixture = module.load_cases(module.FIXTURE)

    assert {(item["category"], item["phrasing"]) for item in fixture["cases"]} == {
        (category, phrasing) for category in module.CATEGORIES for phrasing in module.PHRASINGS
    }
    assert all(item["basis"].strip() for item in fixture["cases"])
    # Questions come in both languages the Agent answers in.
    assert sum("zh-" in item["id"] for item in fixture["cases"]) >= 12
    # The workspace is plainly fictional.
    assert all(
        any(word in item["name"] for word in ("Example", "Demo", "Fictional"))
        for item in fixture["entities"]
    )
    # Every record and relationship is the expected answer of some case.
    cited = {label for item in fixture["cases"] for label in item["expect"]}
    assert {item["label"] for item in fixture["records"] + fixture["relationships"]} <= cited


def test_summary_counts_each_category_and_what_was_answered_without_evidence():
    module = load_evaluator()
    results = module.evaluate()
    counts = module.summary(results)

    for phrasing in module.PHRASINGS:
        assert counts["all"][phrasing] == [
            sum(counts[category][phrasing][index] for category in module.CATEGORIES)
            for index in (0, 1)
        ]
    assert [counts["all"][phrasing][1] for phrasing in module.PHRASINGS] == [65, 42, 11]
    direct_misses = sum(
        result.phrasing == "direct" and bool(result.known_miss) for result in results
    )
    assert counts["all"]["direct"][0] == 65 - direct_misses
    # For unsupported questions the first number counts the ones answered anyway.
    assert counts["all"]["unsupported"][0] == sum(
        result.phrasing == "unsupported" and result.status != "unknown" for result in results
    )


def test_gate_requires_known_misses_to_stay_accurate(monkeypatch):
    module = load_evaluator()
    monkeypatch.setitem(module.KNOWN_MISSES, "factual-name", "no longer true")

    assert module.gate_failures(module.evaluate()) == ["factual-name"]
    assert module.main([]) == 1


def test_gate_detects_a_field_word_answering_for_something_else(monkeypatch):
    import app.retrieval as retrieval

    module = load_evaluator()
    assert not any(
        result.phrasing == "unsupported" and result.status != "unknown"
        for result in module.evaluate()
    )
    monkeypatch.setattr(retrieval, "_asker_owns", lambda text, phrase: True)

    # "What is my dog's name?" is answered with the owner's name again.
    assert set(module.gate_failures(module.evaluate())) >= {
        "factual-unsupported-possessed-name",
        "factual-unsupported-possessed-job",
        "factual-unsupported-name-of",
        "factual-unsupported-possessed-skills",
        "factual-unsupported-zh-possessed-name",
        "factual-unsupported-subject-elsewhere",
        "project-unsupported-possessed",
    }


def test_gate_detects_preferences_that_only_shape_presentation(monkeypatch):
    import app.knowledge as knowledge

    module = load_evaluator()
    monkeypatch.setattr(knowledge.RecordQuery, "names", lambda self, kind, matching: False)
    failures = set(module.gate_failures(module.evaluate()))

    assert {
        "preference-what-do-i-prefer",
        "preference-topic",
        "preference-favorite",
        "preference-like",
        "preference-when",
    } <= failures
    # The listing route and the response style do not depend on a preference word.
    assert not {"preference-list", "preference-style", "preference-respond"} & failures


def test_gate_detects_chinese_question_words_required_of_a_record(monkeypatch):
    import app.knowledge as knowledge

    module = load_evaluator()
    monkeypatch.setattr(knowledge, "without_han_question_words", lambda value: value)
    failures = set(module.gate_failures(module.evaluate()))

    assert {"factual-zh-hometown", "factual-zh-hobby", "factual-zh-person"} <= failures
    assert not any("zh-" not in failure for failure in failures)


def test_gate_detects_an_answer_that_hides_declared_validity(monkeypatch):
    import app.personal_agent as personal_agent

    module = load_evaluator()
    monkeypatch.setattr(personal_agent, "_validity", lambda item, zh: "")

    assert set(module.gate_failures(module.evaluate())) == {
        "temporal-since-when",
        "temporal-how-long",
        "temporal-until-when",
    }


def test_a_reworded_question_may_go_unanswered_but_not_be_answered_with_other_evidence(
    tmp_path,
):
    module = load_evaluator()
    results = {result.case_id: result for result in module.evaluate()}

    # The owner paired "move" with 搬 and "Berlin" with 柏林, so the English question finds
    # the Chinese record; without those pairings it is unanswered, which is acceptable.
    assert results["temporal-reworded-move"].passed
    unpaired = {
        result.case_id: result
        for result in module.evaluate(
            edited_fixture(module, tmp_path, lambda fixture: fixture.update(equivalents=[]))
        )
    }
    unanswered = unpaired["temporal-reworded-move"]
    assert not unanswered.passed and unanswered.acceptable and unanswered.known_miss is None
    assert [
        case_id
        for case_id, result in unpaired.items()
        if result.phrasing == "reworded" and not result.passed
    ] == ["temporal-reworded-move", "temporal-reworded-zh-launch", "preference-reworded-zh-editor"]
    # "For a living" names the role field, and "living" is not looked for elsewhere.
    assert results["factual-reworded-work"].stated == ("role-now",)
    path = edited_fixture(
        module,
        tmp_path,
        lambda fixture: case(fixture, "factual-reworded-work").update(
            expect=["city-now"], allow=[]
        ),
    )
    mistaken = {result.case_id: result for result in module.evaluate(path)}["factual-reworded-work"]
    assert mistaken.wrong == ("role-now",) and not mistaken.acceptable
    assert module.gate_failures(module.evaluate(path)) == ["factual-reworded-work"]


def test_gate_detects_loss_of_relationship_evidence(monkeypatch):
    from app.identity import IdentityStore

    module = load_evaluator()
    monkeypatch.setattr(IdentityStore, "graph", lambda self, **options: ({}, []))
    failures = set(module.gate_failures(module.evaluate()))

    assert {
        "relationship-who-works-on",
        "relationship-zh-who-works-on",
        "relationship-between",
        "relationship-zh-between",
        "relationship-predicate-verb",
        "relationship-work-with",
        "project-my-projects",
    } <= failures
    assert not any(failure.startswith(("factual-", "temporal-")) for failure in failures)


def test_gate_detects_loss_of_the_owner_key_prefixes(monkeypatch):
    import app.retrieval as retrieval

    module = load_evaluator()
    # Without owner key prefixes no unbound record is the owner's, so the owner's own
    # questions lose their answers.
    monkeypatch.setattr(retrieval, "_OWNER_PREFIXES", ())
    failures = set(module.gate_failures(module.evaluate()))

    assert {"factual-city", "factual-languages", "temporal-event-date"} <= failures


@pytest.mark.parametrize(
    "edit,failure",
    [
        (
            lambda fixture: case(fixture, "temporal-event-date").update(contains=["1999-01-01"]),
            "temporal-event-date",
        ),
        (
            lambda fixture: case(fixture, "factual-person-disputed").update(status="known"),
            "factual-person-disputed",
        ),
        (
            lambda fixture: case(fixture, "relationship-who-works-on").update(
                expect=["sam-works-on-orchid"]
            ),
            "relationship-who-works-on",
        ),
        (
            lambda fixture: case(fixture, "factual-person").update(
                expect=["sam-role", "sam-birthday", "sam-city", "sam-works-on-orchid"], allow=[]
            ),
            "factual-person",
        ),
    ],
    ids=["missing-date", "wrong-state", "unexpected-evidence", "missing-evidence"],
)
def test_a_case_fails_on_text_state_or_evidence(tmp_path, edit, failure):
    module = load_evaluator()
    path = edited_fixture(module, tmp_path, edit)

    assert module.gate_failures(module.evaluate(path)) == [failure]


@pytest.mark.parametrize(
    "corrupt",
    [
        lambda fixture: fixture["cases"][1].update(id=fixture["cases"][0]["id"]),
        lambda fixture: fixture["cases"][0].update(expect=["no-such-record"]),
        lambda fixture: fixture["cases"][0].update(allow=fixture["cases"][0]["expect"]),
        lambda fixture: fixture["cases"][0].update(basis=" "),
        lambda fixture: fixture["cases"][0].update(id="temporal-name"),
        lambda fixture: fixture["cases"][0].update(phrasing="unsupported"),
        lambda fixture: fixture["cases"][0].update(status="unknown"),
        lambda fixture: fixture["cases"][0].update(category="biographical"),
        lambda fixture: fixture["records"][1].update(label=fixture["records"][0]["label"]),
        lambda fixture: fixture["records"][0].update(entity="nobody"),
        lambda fixture: fixture["records"][0].update(note="extra"),
        lambda fixture: fixture["relationships"][0].update(evidence="no-such-record"),
        lambda fixture: fixture.update(owner="nobody"),
        lambda fixture: fixture.update(version=2),
    ],
    ids=[
        "duplicate-case",
        "unknown-evidence",
        "expected-and-allowed",
        "empty-basis",
        "id-without-category",
        "unsupported-with-evidence",
        "unknown-with-evidence",
        "unknown-category",
        "duplicate-record",
        "unknown-entity",
        "unknown-record-field",
        "unknown-relationship-evidence",
        "unknown-owner",
        "unknown-version",
    ],
)
def test_invalid_fixture_is_a_setup_error(tmp_path, capsys, corrupt):
    module = load_evaluator()
    path = edited_fixture(module, tmp_path, corrupt)

    assert module.main(["--cases", str(path)]) == 2
    assert "evaluation setup failed" in capsys.readouterr().err


def test_reports_share_the_measurement(capsys):
    module = load_evaluator()
    counts = module.summary(module.evaluate())

    assert module.main([]) == 0
    text = capsys.readouterr().out
    assert "PERSONAL_QUESTIONS_EVAL direct answered {}/{}".format(*counts["all"]["direct"]) in text
    assert text.rstrip().endswith("gate PASS")
    assert module.main(["--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["summary"]["failures"] == []
    assert report["summary"]["all"] == counts["all"]
    assert len(report["results"]) == 118
    assert module.main(["--markdown"]) == 0
    markdown = capsys.readouterr().out
    assert "| Category | Direct answered | Unsupported answered |" in markdown
    assert "| all | {}/{} | {}/{} |".format(
        *counts["all"]["direct"], *counts["all"]["unsupported"]
    ) in markdown.replace(" {}/{} |\n".format(*counts["all"]["reworded"]), "\n")
    assert all(f"`{case_id}`" in markdown for case_id in module.KNOWN_MISSES)
    assert "Gate: PASS" in markdown

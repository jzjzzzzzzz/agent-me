import importlib.util
import json
import sys
from dataclasses import replace
from pathlib import Path

import pytest


def load_evaluator():
    path = Path(__file__).resolve().parents[2] / "scripts" / "evaluate_private_matching.py"
    spec = importlib.util.spec_from_file_location("evaluate_private_matching", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def answered(results, path, stage):
    return sum(
        getattr(result, f"{stage}_pass")
        for result in results
        if result.path == path and result.category != "unsupported"
    )


def test_private_matching_evaluation_is_repeatable_and_passes_its_gate():
    module = load_evaluator()
    results = module.evaluate()

    assert results == module.evaluate()
    assert len(results) == 43 * len(module.PATHS)
    assert module.gate_failures(results) == []
    assert not any(result.before_pass and not result.current_pass for result in results)
    for path in module.PATHS:
        assert answered(results, path, "current") > answered(results, path, "before")
    assert all(result.current_pass for result in results if result.category == "unsupported")


def test_labels_name_real_records_and_explain_themselves():
    from app.retrieval import _OWNER_PREFIXES

    module = load_evaluator()
    records, cases = module.load_cases(module.FIXTURE)

    assert {case["category"] for case in cases} == set(module.CATEGORIES)
    assert all(case["basis"].strip() for case in cases)
    assert sum(not case["relevant"] for case in cases) == 15
    # First-person questions reach unbound records only under owner key prefixes.
    assert all(record["key"].startswith(_OWNER_PREFIXES) for record in records)


def test_gate_detects_loss_of_inflection_folding(monkeypatch):
    import app.knowledge as knowledge

    module = load_evaluator()
    monkeypatch.setattr(knowledge, "fold_inflection", lambda term: term)
    failures = module.gate_failures(module.evaluate())

    assert {"chat:inflection-plan-projects", "personal:inflection-plan-projects"} <= set(failures)
    assert not any(failure.endswith(":literal-two-week-cycles") for failure in failures)
    assert module.main([]) == 1


def test_gate_detects_loss_of_irregular_forms(monkeypatch):
    import app.knowledge as knowledge

    module = load_evaluator()
    monkeypatch.setattr(knowledge, "IRREGULAR_FORMS", {})
    failures = set(module.gate_failures(module.evaluate()))

    assert {
        f"{path}:{case}"
        for path in module.PATHS
        for case in (
            "irregular-run-marathons",
            "irregular-written-design-notes",
            "irregular-run-half-marathon",
        )
    } <= failures
    # A kind word still answers this one, and regular forms are untouched.
    assert not any(failure.endswith(":irregular-choose-sqlite") for failure in failures)
    assert not any(":inflection-" in failure for failure in failures)
    assert module.main([]) == 1


def test_gate_detects_folded_partial_matches(monkeypatch):
    import app.knowledge as knowledge

    module = load_evaluator()
    overlap = knowledge.RecordQuery.overlap
    monkeypatch.setattr(
        knowledge.RecordQuery,
        "overlap",
        lambda query, record, matching: overlap(
            query, record, replace(matching, exact_partial_matches=False)
        ),
    )
    failures = set(module.gate_failures(module.evaluate()))

    # The unsupported question is grounded, and a known miss starts to pass.
    assert {
        "chat:unsupported-plan-two-week-holidays",
        "personal:unsupported-plan-two-week-holidays",
        "chat:inflection-bake-sourdough-weekends",
        "personal:inflection-bake-sourdough-weekends",
    } <= failures
    assert module.main([]) == 1


def test_gate_requires_known_misses_to_stay_accurate(monkeypatch):
    module = load_evaluator()
    monkeypatch.setitem(module.KNOWN_MISSES, "chat:inflection-plan-projects", "no longer true")

    assert module.gate_failures(module.evaluate()) == ["chat:inflection-plan-projects"]


@pytest.mark.parametrize(
    "corrupt",
    [
        lambda fixture: fixture["cases"][1].update(id=fixture["cases"][0]["id"]),
        lambda fixture: fixture["cases"][0].update(relevant=["no-such-record"]),
        lambda fixture: fixture["records"][1].update(label=fixture["records"][0]["label"]),
        lambda fixture: fixture["cases"][0].update(basis=" "),
    ],
    ids=["duplicate-case", "unknown-record", "duplicate-record", "empty-basis"],
)
def test_invalid_fixture_is_a_setup_error(tmp_path, capsys, corrupt):
    module = load_evaluator()
    fixture = json.loads(module.FIXTURE.read_text(encoding="utf-8"))
    corrupt(fixture)
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(fixture), encoding="utf-8")

    assert module.main(["--cases", str(path)]) == 2
    assert "evaluation setup failed" in capsys.readouterr().err


def test_json_and_markdown_reports_share_the_measurement(capsys):
    module = load_evaluator()

    assert module.main(["--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["summary"]["failures"] == []
    for path in module.PATHS:
        assert report["summary"][f"{path} current"]["unsupported_grounded"] == 0
    assert module.main(["--markdown"]) == 0
    markdown = capsys.readouterr().out
    assert "| chat recall, folding in partial matches |" in markdown
    assert "| personal retrieval, default without irregular forms |" in markdown
    assert "| personal retrieval, default (after) |" in markdown
    assert "Gate: PASS" in markdown

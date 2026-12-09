import importlib.util
import json
import sys
from dataclasses import replace
from pathlib import Path


def load_evaluator():
    path = Path(__file__).resolve().parents[2] / "scripts" / "evaluate_public_retrieval.py"
    spec = importlib.util.spec_from_file_location("evaluate_public_retrieval", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_public_retrieval_evaluation_is_repeatable_and_passes_its_gate():
    module = load_evaluator()
    results = module.evaluate()

    assert results == module.evaluate()
    assert len(results) == 39
    assert module.gate_failures(results) == []
    assert not any(result.literal_pass and not result.current_pass for result in results)
    assert sum(result.current_pass for result in results) > sum(
        result.literal_pass for result in results
    )
    assert all(result.current_pass for result in results if result.category == "unsupported")


def test_labels_name_real_documents_and_explain_themselves():
    module = load_evaluator()
    _, cases = module.load_cases(module.FIXTURE)

    assert {case["category"] for case in cases} == set(module.CATEGORIES)
    assert all(case["basis"].strip() for case in cases)
    assert sum(not case["relevant"] for case in cases) == 13


def test_gate_detects_loss_of_inflection_folding(monkeypatch):
    import app.knowledge as knowledge

    module = load_evaluator()
    monkeypatch.setattr(knowledge, "fold_inflection", lambda term: term)
    failures = module.gate_failures(module.evaluate())

    assert "inflection-plan-projects" in failures
    assert "literal-rust" not in failures
    assert module.main([]) == 1


def test_gate_detects_loss_of_the_distinctive_support_guard(monkeypatch):
    import app.knowledge as knowledge

    module = load_evaluator()
    monkeypatch.setattr(knowledge, "_has_distinctive_support", lambda *_: True)
    failures = module.gate_failures(module.evaluate())

    assert {"unsupported-poetry", "unsupported-bridges", "unsupported-mars"} <= set(failures)
    assert module.main([]) == 1


def test_gate_detects_loss_of_heading_context(monkeypatch):
    import app.knowledge as knowledge

    module = load_evaluator()
    before = module.evaluate()
    chunks = knowledge._content_chunks
    monkeypatch.setattr(
        knowledge,
        "_content_chunks",
        lambda text: [replace(chunk, headings=()) for chunk in chunks(text)],
    )
    after = module.evaluate()

    assert module.gate_failures(after) == ["possessive-morning-routine"]
    # The literal baseline never reads headings, so losing them changes none of its results.
    assert [result.literal for result in after] == [result.literal for result in before]
    assert module.main([]) == 1


def test_gate_requires_known_misses_to_stay_accurate(monkeypatch):
    module = load_evaluator()
    monkeypatch.setitem(module.KNOWN_MISSES, "inflection-plan-projects", "no longer true")

    assert module.gate_failures(module.evaluate()) == ["inflection-plan-projects"]


def test_invalid_fixture_is_a_setup_error(tmp_path, capsys):
    module = load_evaluator()
    fixture = json.loads(module.FIXTURE.read_text(encoding="utf-8"))
    fixture["cases"][1]["id"] = fixture["cases"][0]["id"]
    (tmp_path / "corpus").mkdir()
    (tmp_path / "corpus" / "work.md").write_text("Example.", encoding="utf-8")
    fixture["corpus"] = "corpus"
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(fixture), encoding="utf-8")

    assert module.main(["--cases", str(path)]) == 2
    assert "evaluation setup failed" in capsys.readouterr().err


def test_json_and_markdown_reports_share_the_measurement(capsys):
    module = load_evaluator()

    assert module.main(["--json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["summary"]["current"]["unsupported_grounded"] == 0
    assert report["summary"]["failures"] == []
    assert module.main(["--markdown"]) == 0
    markdown = capsys.readouterr().out
    assert "| folding and guard, no headings |" in markdown
    assert "| default (after) |" in markdown
    assert "Gate: PASS" in markdown

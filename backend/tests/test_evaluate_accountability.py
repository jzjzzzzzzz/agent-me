import importlib.util
import sys
from pathlib import Path


def load_evaluator():
    path = Path(__file__).resolve().parents[2] / "scripts" / "evaluate_accountability.py"
    spec = importlib.util.spec_from_file_location("evaluate_accountability", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_accountability_evaluation_is_repeatable_and_labels_are_explicit():
    module = load_evaluator()
    first = module.evaluate()
    assert first == module.evaluate()
    assert len(first) == 18
    assert len({result.case_id for result in first}) == len(first)
    assert all(result.passed for result in first)
    assert module.main() == 0


def test_accountability_evaluation_fails_without_question_routing(monkeypatch):
    import app.accountability as accountability

    module = load_evaluator()
    monkeypatch.setattr(accountability, "route", lambda question: None)
    results = {result.case_id: result.passed for result in module.evaluate()}
    assert not results["where-did-that-come-from"]
    assert not results["what-are-you-uncertain-about"]
    # Ordinary questions do not depend on the accountability route.
    assert results["what-do-you-know"] and results["owner-question-is-not-a-provenance-question"]
    assert module.main() == 1


def test_accountability_evaluation_fails_when_sensitive_history_leaks(monkeypatch):
    import app.accountability as accountability

    module = load_evaluator()
    original = accountability._all_uncertain

    def leaky(retriever, request):
        return original(retriever, request.model_copy(update={"allow_sensitive": True}))

    monkeypatch.setattr(accountability, "_all_uncertain", leaky)
    results = {result.case_id: result.passed for result in module.evaluate()}
    assert not results["what-are-you-uncertain-about"]

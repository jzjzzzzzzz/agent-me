import importlib.util
import json
import sys
from pathlib import Path

import pytest


def load(name):
    path = Path(__file__).resolve().parents[2] / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_stable_adaptive_fixture_and_real_snapshot():
    m = load("evaluate_adaptive")
    first = m.evaluate()
    second = m.evaluate()
    target = json.loads((m.ROOT / "backend/tests/fixtures/adaptiveResults.json").read_text())
    assert m.snapshot(first) == m.snapshot(second) == target
    assert first["choices"] == second["choices"]
    assert first["choices"]["no_decisions"]["predictions"] == [None] * 7
    assert first["choices"]["weighted"]["abstention"] == 1
    rows = first["results"]["temporal"]["cases"]
    assert {x["case"][0] for x in rows + first["interventions"]} == set("ABCDEFGHIJKLMNO")
    assert all(r["expected"] == r["delivered"] for r in first["interventions"])
    assert not any(row["stale"] or row["privacy"] for row in rows)
    assert all(not x["retrieve"] for x in first["results"]["none"]["cases"])
    assert first["performance"]["changed_encodings"] == 1
    assert "SecretRaga" not in json.dumps(first)
    assert m.ranks(["off", "correct"], ["correct"])["mrr"] == 0.5
    assert m.ranks([], [])["precision_at_k"] is None


def test_adapter_contracts_and_label_isolation(tmp_path):
    m = load("adaptive_datasets")
    path = tmp_path / "fictional.jsonl"
    with pytest.raises(PermissionError):
        m.inspect("longmemeval", path)
    question = dict(
        question_id="one",
        question="Which?",
        answer="hidden",
        haystack_session_ids=["a"],
        haystack_sessions=[[dict(role="user", content="Text", has_answer=True)]],
        answer_session_ids=["a"],
    )
    sample = next(m.adapt("longmemeval", question))
    assert "has_answer" not in str(sample.inputs)
    path.write_text(json.dumps(question) + "\n")
    assert m.inspect("longmemeval", path, authorized=True) == {"qa": 1}
    locomo = dict(
        sample_id="one",
        conversation={"session_1": [dict(speaker="A", text="Hi", dia_id="1")]},
        qa=[dict(question="Hi?", answer="hidden", category=2, evidence=["1"]), dict(category=5)],
    )
    assert len(list(m.adapt("locomo", locomo))) == 1
    pointer = dict(
        question_id="one",
        end_index_in_shared_context=20,
        user_question_or_message="What?",
        all_options="one two",
        shared_context_id="a",
        correct_answer="hidden",
    )
    event = dict(
        persona_id=1, event_id="e", timestamp=1500, event_summary="Fiction", preferences="hidden"
    )
    prompt = dict(
        id="test",
        conversation="Text",
        correct_letter="A",
        options=json.dumps([dict(letter=k, option="Choice " + k, value="hidden") for k in "ABCDE"]),
    )
    for key, row in [
        ("longmemeval", question),
        ("locomo", locomo),
        ("personamem", pointer),
        ("personamem-v3", event),
        ("horizonbench", prompt),
    ]:
        assert "hidden" not in str(next(m.adapt(key, row)).inputs)
    path.write_text(json.dumps({**prompt, "options": "Not valid"}) + "\n")
    with pytest.raises(ValueError, match="line 1"):
        m.inspect("horizonbench", path, authorized=True)

from datetime import date

import pytest
from pydantic import ValidationError

from app.memory import Store
from app.memory_models import Entry
from app.temporal_metric import calculate, chart, predict
from app.twin_atlas import AtlasRequest, build

AUTH = {"Authorization": "Bearer " + "t" * 40}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2024-01-31 加 1 个月", "2024-02-29"),
        ("What date is 12 days before 2025-01-04?", "2024-12-23"),
        ("2024-02-29 之后的 3 天是哪天？", "2024-03-03"),
        ("2 weeks after 2024-11-02", "2024-11-16"),
        ("2023-12-06 plus 1 year", "2024-12-06"),
    ],
)
def test_numeric_transport(text, expected):
    calc = calculate(text)
    assert calc.end == date.fromisoformat(expected)
    assert calc.margin > 0


@pytest.mark.parametrize(
    "text",
    [
        "",
        "before 2024-02-31",
        "tomorrow",
        "2025-01-01 ±0.5 years",
        "2023-02-29 plus 7 days",
        "2000-01-01 plus -3 days",
        "2024-01-01 / 2025-01-01 plus 3 days",
        "9999-12-31 plus 4 months",
        "0001-01-01 minus 7 weeks",
        "2025-02-05 3 days 2 hours",
        "2024-01-01 plus 2" + "0" * 400 + " days",
    ],
)
def test_calculator_fails_closed(text):
    assert calculate(text) is None


def test_no_compound_label_and_unseen_transfer(tmp_path):
    assert [step for op, step in chart(False).joint if op == "weekday"] == [0]
    assert predict("🎨") is None
    store = Store(tmp_path)

    def add(day):
        row = store.add(
            Entry(
                kind="event",
                key=f"walk.{day}",
                content=f"#walk note {day}",
                occurred_at=day + "T12:00Z",
            )
        )
        store.confirm(row["id"], [], 1)
        return row["id"]

    early = add("2024-02-29")
    add("2024-03-02")
    a = build(store, AtlasRequest(question="latest #walk"))
    for text in ["那个更旧的记录是星期几", "What weekday was the one immediately before?"]:
        query = AtlasRequest(question=text, manifold=True, trail=a.trail)
        out = build(store, query)
        assert out.resolution.number == 4 and out.resolution.displacement == -1
        assert out.resolution.learned == "weekday"
        assert out.archive[0].path.startswith("memory/" + early + "@")
        assert build(store, query, flat_ablation=True).resolution.number == 6
        assert build(store, query.model_copy(update={"manifold": False})).resolution.number == 6
    for question in ("next or previous?", "not the older item", "next on 2024-02-31"):
        blocked = build(store, AtlasRequest(question=question, trail=a.trail, manifold=True))
        assert not blocked.archive and blocked.resolution.kind == "clarify"
    store.delete(early)
    stale = build(store, query)
    assert stale.resolution.kind == "stale" and not stale.archive and not stale.trail
    with pytest.raises(ValidationError):
        AtlasRequest(question="next", flat_ablation=True)
    with pytest.raises(ValidationError):
        AtlasRequest(question="next", manifold="true")


async def test_arithmetic_is_not_an_episode(personal):
    client, _ = personal
    url = "/api/v1/personal/twin/calendar"
    body = {"question": "2024-01-31 加 1 个月"}
    assert (await client.post(url, json=body)).status_code == 401
    assert (await client.post(url, headers=AUTH, json={**body, "trail": []})).status_code == 422
    assert (await client.post(url, headers=AUTH, json={"question": "?"})).json() == {"result": None}
    out = await client.post(url, headers=AUTH, json=body)
    assert out.status_code == 200
    calc = out.json()["result"]
    assert calc["end"] == "2024-02-29" and calc["unit"] == "m" and calc["amount"] == 1

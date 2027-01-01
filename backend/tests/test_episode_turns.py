from datetime import date

import pytest
from pydantic import ValidationError

from app.episode_dates import resolve_day
from app.memory import MemoryInputError, Store
from app.memory_models import Entry
from app.twin_atlas import AtlasRequest, build


def add(store, at, text, **kwargs):
    item = store.add(
        Entry(kind="event", key="notes." + at + text[:4], content=text, occurred_at=at, **kwargs)
    )
    store.confirm(item["id"], [], 1)
    return item["id"]


def ask(store, q, prior=None, **settings):
    return build(store, AtlasRequest(question=q, trail=prior.trail if prior else (), **settings))


@pytest.fixture
def db(tmp_path):
    store = Store(tmp_path)
    add(store, "2024-03-04T12:00Z", "entered #skating")
    add(store, "2024-01-31T12:00Z", "won #skating")
    add(store, "2024-02-29T12:00Z", "skipped #skating")
    add(store, "2024-02-29T18:00Z", "排练 #合唱")
    add(store, "2024-03-01T10:00Z", "演出 #合唱")
    return store


def test_chained_switch_comparison_and_revision(db):
    a = ask(db, "When was my second to last skating session?")
    assert a.answer == "2024-02-29 · skipped #skating"
    g = ask(db, "How many days since the previous one?", a)
    assert g.resolution.number == 29 and g.trail == a.trail
    assert [r.text.split()[0] for r in g.archive] == ["skipped", "won"]
    b = ask(db, "合唱最后一次是几号？", g)
    assert b.answer.startswith("2024-03-01")
    assert ask(db, "上一次", b).answer.startswith("2024-02-29")
    back = ask(db, "说回刚才的 #skating", b)
    assert back.answer == a.answer
    assert ask(db, "不是上一个，是下一条", back).answer.startswith("2024-03-04")
    assert ask(db, "那天星期几", back, language="zh").answer.endswith("星期四")
    assert ask(db, "four days later?", back).answer.startswith("2024-03-04")
    assert ask(db, "那天四天后呢？", back).answer.startswith("2024-03-04")
    assert ask(db, "two entries forward", back).resolution.kind == "missing"


def test_ambiguity_and_stale_state_cannot_select(db):
    a = ask(db, "first #skating")
    for q in [
        "next or previous?",
        "next on 2024-03-04",
        "on 2024-02-31",
        "next #unrelated",
        "上一个还是下一个？",
        "latest #skating and #合唱",
        "next week",
    ]:
        result = ask(db, q, a)
        assert not result.archive and result.resolution.kind == "clarify", q
    assert ask(db, "next 2024-02-29", a).answer.startswith("2024-02-29")
    assert ask(db, "latest #skating 2024-03-01").resolution.kind == "clarify"
    blank = ask(db, "what is my role?", a)
    assert blank.trail[0].parked and not blank.resolution
    blocked = ask(db, "next", blank)
    assert not blocked.archive and blocked.trail[0].parked
    assert ask(db, "back to #skating", blocked).answer == a.answer
    assert ask(db, "next", a, calendar_zone="Asia/Taipei").resolution.kind == "stale"
    assert ask(db, "next", a, as_of="2024-02-01T01:00Z").resolution.kind == "stale"
    add(db, "2024-02-10T00:00Z", "new #skating")
    changed = ask(db, "next", a)
    assert changed.resolution.kind == "stale" and not changed.trail and not changed.archive
    with pytest.raises(ValidationError):
        AtlasRequest(question="q", trail=a.trail * 5)
    with pytest.raises(MemoryInputError):
        ask(db, "next", a, calendar_zone="../etc")


def test_revocation_ties_and_visibility(db):
    ident = add(db, "2024-03-09T12:00Z", "withdrawn #skating")
    last = ask(db, "#skating latest")
    assert "withdrawn" in last.answer
    db.delete(ident)
    after = ask(db, "previous", last)
    assert not after.archive and not after.trail and "withdrawn" not in after.model_dump_json()
    add(db, "2024-03-12T12:00Z", "secret #skating", sensitivity="sensitive")
    add(db, "2024-03-13T12:00Z", "inferred #skating", belief="inferred")
    assert ask(db, "#skating latest").answer.startswith("2024-03-04")
    add(db, "2024-03-04T12:00Z", "different #skating")
    result = ask(db, "#skating latest")
    assert not result.archive and result.resolution.kind == "clarify"


def test_dst_budget_and_civil_time(db):
    add(db, "2024-03-10T04:30Z", "#race " + "x" * 1500)
    add(db, "2024-03-10T07:30Z", "#race " + "y" * 1500)
    assert ask(db, "#race 2024-03-10").resolution.kind == "clarify"
    opts = dict(budget=320, calendar_zone="America/New_York")
    a = ask(db, "#race 2024-03-09", **opts)
    g = ask(db, "how many days until the next one?", a, **opts)
    assert g.resolution.number == 1 and len(g.archive) == 2 and g.trail == a.trail
    assert len(g.brief) <= 320 and all(r.excerpt for r in g.archive)
    assert all(r.path in g.brief for r in g.archive)
    assert ask(db, "#race yesterday", as_of="2024-03-10T16:00Z", **opts).answer.startswith(
        "2024-03-09"
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("one month ago", "2024-02-29"),
        ("上周五", "2024-03-22"),
        ("last Friday", "2024-03-29"),
        ("two days from today", "2024-04-02"),
        ("大前天", "2024-03-28"),
        ("２０２４年二月二十九日", "2024-02-29"),
        ("on November 3rd, 2021", "2021-11-03"),
        ("15th of May 2025", "2025-05-15"),
        ("next Wednesday", "2024-04-03"),
        ("今年三月十二号", "2024-03-12"),
        ("tomorrow or yesterday", None),
        ("2023年2月29日", None),
        ("01/02/2022", None),
        ("tomorrow", "2024-04-01"),
        ("2024-02-29 and 2024-03-01", None),
    ],
)
def test_day(text, expected):
    assert resolve_day(text, date(2024, 3, 31)) == (
        date.fromisoformat(expected) if expected else None
    )


async def test_wire_roundtrip(personal):
    client, settings = personal
    store = Store(settings.personal_data_dir)
    add(store, "2024-05-31T23:00Z", "late #dinner")
    add(store, "2024-06-02T21:00Z", "early #dinner")
    auth = {"Authorization": "Bearer " + "t" * 40}
    url = "/api/v1/personal/twin"
    first = (await client.post(url, headers=auth, json={"question": "first #dinner"})).json()
    query = {"question": "next", "trail": first["trail"]}
    assert (await client.post(url, json=query)).status_code == 401
    result = await client.post(url, headers=auth, json=query)
    assert result.json()["answer"].startswith("2024-06-02")
    assert (
        await client.post(url, headers=auth, json={**query, "trail": [{"text": "lie"}]})
    ).status_code == 422


def test_projection_is_not_an_interruption(db):
    a = ask(db, "#skating first")
    projection = ask(db, "几月几号来着？", a)
    assert projection.trail == a.trail and projection.resolution.kind == "entry"
    assert ask(db, "下一条", projection).answer.startswith("2024-02-29")
    b = ask(db, "#合唱 第一次", projection)
    paused = ask(db, "Do I prefer Spanish?", b)
    assert len(paused.trail) == 2 and all(t.parked for t in paused.trail)
    assert not ask(db, "Next entry", paused).archive
    assert ask(db, "说回合唱", paused).answer == b.answer
    assert ask(db, "Back to #skating", paused).answer == a.answer
    assert not ask(db, "", paused).trail
    add(db, "2024-06-04T00:00Z", "new #skating")
    assert not ask(db, "Back to #skating", paused).archive


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("earlier note", "later note"),
        ("更早的记录呢", "更晚的记录呢"),
        ("older item", "newer item"),
    ],
)
def test_contrastive_proposals_only_move_validated_positions(db, left, right):
    a = ask(db, "second #skating")
    for text, axis, day in [(left, "earlier", "2024-01-31"), (right, "later", "2024-03-04")]:
        assert not ask(db, text, a, compass=False).resolution
        shifted = ask(db, text, a, compass=True)
        assert shifted.resolution.axis == axis and shifted.resolution.margin >= 0.12
        assert shifted.answer.startswith(day)
        assert not ask(db, text, compass=True).trail
    assert not ask(db, "next", a, compass=True).resolution.axis
    add(db, "2024-01-18T00:00Z", "changed #skating")
    assert ask(db, left, a, compass=True).resolution.kind == "stale"


@pytest.mark.parametrize(
    "query",
    [
        "earlier or later?",
        "一会儿下雨吗",
        "not an older item",
        "a newer computer",
        "show an earlier film",
        "早晚都要去",
        "two steps ahead",
        "later note #unknown",
        "older and newer items",
        "这不是较晚的记录",
    ],
)
def test_geometric_veto(query):
    from app.episode_compass import project

    assert project(query, named=False) is None

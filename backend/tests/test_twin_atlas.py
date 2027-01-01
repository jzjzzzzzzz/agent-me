import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app import decisions
from app.identity import IdentityStore
from app.learning import LearningPipeline
from app.memory import MemoryConflict, Store
from app.memory_models import EntityInput, Entry, IngestionInput, MemoryExport, SourceInput
from app.twin_atlas import AtlasRequest, build
from app.twin_patterns import Trial, Witness, features, replay, split, unique

BASE = "/api/v1/personal"
AUTH = {"Authorization": "Bearer " + "t" * 40}
START = datetime(2025, 1, 1, tzinfo=UTC)
EXAMPLES = Path(__file__).resolve().parents[2] / "docs/examples"


def ingest(store, text):
    pipeline = LearningPipeline(store)
    source = pipeline.register(SourceInput(name="fixture", kind="document"))
    pipeline.approve(source["id"], expected_revision=1)
    payload = IngestionInput(mode="journal", content=text, expected_source_revision=2)
    return pipeline, source["id"], payload, pipeline.ingest(source["id"], payload)


def approve(store, run):
    assert run["status"] == "completed"
    for row in run["items"]:
        store.confirm(row["memory_id"], [], 1)


def add(store, key, value, kind="fact", **extra):
    row = store.add(Entry(kind=kind, key=key, content=value, **extra))
    store.confirm(row["id"], [], 1)
    return row["id"]


def view(store, **opts):
    return build(store, AtlasRequest(**opts))


@pytest.mark.parametrize("lang", ["zh", "en"])
async def test_journal_to_decision_review_and_revocation(personal, lang):
    client, config = personal
    store = Store(config.personal_data_dir)
    text = (EXAMPLES / f"atlas.{lang}.md").read_text(encoding="utf-8").replace("\n", "\r\n")
    url = BASE + "/twin"
    assert (await client.post(url, json={})).status_code == 401
    assert (await client.post("/api/v1/twin", json={})).status_code == 404
    response = await client.post(
        BASE + "/learning/sources", headers=AUTH, json=dict(kind="document", name="test")
    )
    path = BASE + "/learning/sources/" + response.json()["id"]
    body = dict(content=text, mode="journal", expected_source_revision=2)
    res = await client.post(
        path + "/ingest", headers=AUTH, json={**body, "expected_source_revision": 1}
    )
    assert res.status_code == 403
    await client.post(path + "/review", headers=AUTH, json=dict(approved=True, expected_revision=1))
    run = (await client.post(path + "/ingest", headers=AUTH, json=body)).json()
    assert len(run["items"]) == 12
    assert not view(store).counts
    for item in run["items"]:
        origin = LearningPipeline(store).origins(item["memory_id"])[0]
        assert text[origin["start"] : origin["end"]] == origin["excerpt"]
    approve(store, run)
    assert (await client.post(path + "/ingest", headers=AUTH, json=body)).json()["replayed"]
    MemoryExport.model_validate(store.export())

    async def ask(status=200, **kw):
        res = await client.post(url, json={"language": lang, **kw}, headers=AUTH)
        assert res.status_code == status, res.text
        assert res.headers["cache-control"] == "no-store"
        return res.json()

    atlas = await ask()
    assert atlas["counts"] == dict(fact=3, preference=1, event=2, decision=6)
    (rule,) = atlas["patterns"]
    assert rule["pivot"] == ("团队" if lang == "zh" else "Team")
    assert rule["replay"]["comparable"] == 0  # retrospective import
    assert rule["advantage"] == 2
    local, remote = rule["branches"]
    assert (local["support"], local["total"], remote["total"]) == (3, 4, 2)
    question = (
        "设计评审，那如果团队是异地呢？" if lang == "zh" else "Design review, if team is remote?"
    )
    reply = await ask(question=question)
    assert reply["patterns"][0]["winner"] == remote["winner"]
    assert remote["winner"] in reply["answer"]
    negation = "设计评审，不是异地" if lang == "zh" else "Design review, not remote"
    assert (await ask(question=negation))["patterns"][0]["pivot"]
    focus = {**rule["focus"], "replies": [local["value"]]}
    resolved = (await ask(follow=focus))["patterns"][0]
    assert resolved["winner"] == local["winner"] and resolved["total"] == 4
    assert {item["choice"] for item in resolved["evidence"]} == set(rule["alternatives"])
    assert not store.history()
    await ask(422, follow={**focus, "replies": ["wrong"]})
    await ask(422, allow_sensitive=True)
    await ask(422, known_at=123)
    await ask(422, as_of="2025-01-01T00:00")
    await ask(422, known_at="2099-01-01T12:00Z")
    await ask(422, known_at="2025-01-01T12:00Z", compare_at="2025-01-01T12:00Z")
    await client.post(
        path + "/review", headers=AUTH, json=dict(approved=False, expected_revision=2)
    )
    assert not (await ask(known_at=atlas["known_at"]))["counts"]
    await ask(409, follow=focus)


@pytest.mark.parametrize(
    "bad",
    [
        "## 2025-01-01T23:00",
        "## 2025-02-30T08:00Z",
        "## 2025-01-01T00:00+00:89",
        "## 2025-02-02T08:00Z / 2025-01-01T00:00Z",
        "- 偏好：缺少字段",
        "- choice: t | a,b | x | c | reason",
        "- 选择: t | a,a | x | a | why",
        "- 选择: t | a,b | c",
        "- choice: t | a,b | c | a | ",
        "not a bullet",
        "- unknown key: something",
    ],
)
def test_malformed_journal_never_partially_inserts(tmp_path, bad):
    db = Store(str(tmp_path))
    _, _, _, run = ingest(db, "## 2025-01-01T00:00Z\n- event: first\n" + bad)
    assert run["status"] == "failed"
    assert not db.entries()


def test_clocks_diff_forget_and_endpoints(tmp_path):
    db = Store(str(tmp_path))
    _, _, _, run = ingest(
        db,
        """## 2025-01-01T08:00+08:00 / 2025-02-01T00:00Z
- fact identity.role: pilot
## 2025-02-01T00:00Z
- fact identity.role: designer
- event: First lamp
- event: First vase""",
    )
    approve(db, run)
    assert not view(db, known_at=START).core
    assert view(db, as_of=START).core[0].text == "pilot"
    boundary = view(db, as_of="2025-02-01T00:00Z")
    assert boundary.core[0].text == "designer" and len(boundary.archive) == 2
    item = run["items"][1]["memory_id"]
    db.edit(item, Entry(key="identity.role", content="maker"), 2)
    assert not view(db).core
    db.confirm(item, [], 3)
    (delta,) = view(db, compare_at=boundary.known_at).changes
    assert delta.before.text == "designer" and delta.after.text == "maker"
    assert delta.before.path.endswith("@2") and delta.after.path.endswith("@4")
    db.delete(item, 4)
    assert "designer" not in view(db, known_at=boundary.known_at).model_dump_json()


def test_private_scope_alias_conflicts_and_linked_evidence(tmp_path):
    db = Store(str(tmp_path))
    identity = IdentityStore(db)
    project = identity.add(EntityInput(kind="project", name="Studio"))
    identity.confirm(project["id"], 1)
    key = project["id"]
    add(db, "identity.name", "OWNER")
    add(db, "profile.name", "OTHER")
    add(db, "identity.name", "REDACTED", entity_id=key)
    add(db, "response.style", "GLOBAL", kind="preference")
    add(db, "response.style", "PROJECT", kind="preference", entity_id=key)
    add(db, "response.style@private", "REDACTED", kind="preference")
    add(db, "unknown", "REDACTED", belief="inferred")
    add(db, "weak", "REDACTED", confidence=0.1)
    add(db, "sensitive", "REDACTED", sensitivity="sensitive")
    add(db, "expired", "REDACTED", valid_until=START)
    db.add(Entry(key="pending", content="REDACTED"))
    local = view(db, project_id=key)
    assert "REDACTED" not in local.model_dump_json()
    assert "PROJECT" in local.brief and "GLOBAL" not in local.brief
    assert "GLOBAL" in view(db).brief and "PROJECT" not in view(db).brief
    assert local.total_disputes == 1 and "OWNER" not in local.brief
    assert "disagree" in view(db, question="What is my name?").answer
    add(db, "event.one", "glazes #pottery", kind="event", occurred_at=START)
    add(db, "event.two", "porcelain #pottery #wheel", kind="event", occurred_at=START)
    add(db, "event.three", "clay #wheel", kind="event", occurred_at=START)
    linked = view(db, question="glazes")
    assert len(linked.archive) == len(linked.related) == 1
    assert "porcelain" in linked.related[0].text and "clay" not in linked.brief


def test_budget_json_escaping_and_coverage(tmp_path):
    db = Store(str(tmp_path))
    for index in range(10):
        add(db, f"identity.long{index}", ('灯\n"\\' * 490) + "🛶")
    add(db, "response.style", "short", kind="preference")
    for n in (320, 600, 1400, 4000):
        atlas = view(db, budget=n)
        assert 0 < len(atlas.brief) <= n
        records = [json.loads(line) for line in atlas.brief.split("\n")]
        assert len(records) == len(atlas.core)
        assert any(r[-1] for r in records)
        assert all(
            row[0] == e.path and row[3] == e.text
            for row, e in zip(records, atlas.core, strict=True)
        )


def test_choice_update_cannot_replay_prior_focus(tmp_path):
    db = Store(str(tmp_path))
    _, _, _, run = ingest(db, (EXAMPLES / "atlas.en.md").read_text(encoding="utf-8"))
    approve(db, run)
    focus = view(db).patterns[0].focus
    item = decisions.propose(
        db,
        decisions.Observation(
            context="Design review",
            alternatives=["Video", "Studio"],
            constraints=["Team=Local"],
            selected="Video",
            rationale="Travel",
            timestamp=START + timedelta(days=92),
        ),
    )
    assert view(db, follow=focus).patterns[0].total == 6
    db.confirm(item["id"], [], 1)
    with pytest.raises(MemoryConflict):
        view(db, follow=focus)
    (rule,) = view(db).patterns
    assert rule.total == 7 and not rule.branches
    assert rule.winner == "Video"


def trial(i, label, group, delay=1):
    at = START + timedelta(days=i)
    witness = Witness(
        path=str(i),
        at=at,
        choice=label,
        reasons="unseen",
        conditions=[group],
        outcome=None,
        feedback=None,
    )
    return Trial(witness, features([group]), at + timedelta(hours=delay), ("A", "B"), "design")


def test_no_future_replay_and_actual_cost():
    data = [trial(i, "AB"[i % 2], str(i % 2)) for i in range(8)]
    rows, n = unique(data + [data[0]])
    assert len(rows) == 8 and n == 0
    assert unique(data + [trial(1, "A", "1")])[1] == 1
    assert not features(["x=Y", "x=Z"])
    assert not split(data[:3], set())
    assert not split([trial(i, "A", str(i % 2)) for i in range(8)], set())
    result = replay(rows)
    assert result.comparable == 6 and result.questions == 4 and result.fixed == 4
    assert result.direct == 0 and result.conditional == 4
    late = [trial(i, "AB"[i % 2], str(i % 2), delay=1000) for i in range(8)]
    assert replay(late).comparable == 0
    check = replay([trial(10, "A", "1"), *rows])
    assert check.harmed == 0 and check.questions == 5


def test_cli_examples_are_per_topic_not_invented_comparisons(tmp_path, capsys):
    from app.agent_cli import main

    db = Store(str(tmp_path))
    text = (EXAMPLES / "atlas.en.md").read_text(encoding="utf-8")
    pipeline, source, _, run = ingest(db, text)
    approve(db, run)

    def preview(*args):
        assert main(["--data-dir", str(tmp_path), "twin", *args]) == 0
        return json.loads(capsys.readouterr().out)

    assert "designer" in preview("--question", "What is my role?")["answer"]
    records = preview("--examples-for", "Design review")["examples"]
    assert len(records) == 6
    inputs = [json.loads(r["messages"][0]["content"]) for r in records]
    assert all(set(i) == {"context", "options", "conditions"} for i in inputs)
    assert all(
        r["messages"][1]["content"] in i["options"] for r, i in zip(records, inputs, strict=True)
    )
    assert not any(token in str(records) for token in ("glazes", "Firefly", "Rowan", "Snow"))
    assert not preview("--examples-for", "review")["examples"]
    pipeline.approve(source, approved=False, expected_revision=2)
    assert not preview("--examples-for", "Design review")["examples"]

"""MCP boundaries: use the actual Python SDK and disposable owner workspaces."""

import os
import sqlite3
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from app.identity import IdentityStore
from app.learning import LearningPipeline
from app.mcp_access import ReadStore, issue, load_grant
from app.mcp_server import Access
from app.memory import MemoryConflict, Store
from app.memory_models import EntityInput, Entry, IngestionInput, SourceInput

ROOT = Path(__file__).resolve().parents[2]
POSIX = pytest.mark.skipif(os.name != "posix", reason="File grants require POSIX permissions")


def parameters(*args):
    return StdioServerParameters(
        command=sys.executable, args=[str(ROOT / "scripts/agent_me_mcp.py"), "serve", *args]
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("lang", ["en", "zh"])
async def test_real_stdio_demo(lang):
    zh = lang == "zh"
    async with stdio_client(parameters("--demo", lang)) as (reader, writer):
        async with ClientSession(reader, writer) as client:
            await client.initialize()
            tools = (await client.list_tools()).tools
            assert {t.name for t in tools} == {"memory_search", "decision_pattern"}
            assert all(
                t.annotations.readOnlyHint and not t.annotations.openWorldHint for t in tools
            )
            assert all(t.inputSchema["additionalProperties"] is False for t in tools)

            query = {"query": "#萤火" if zh else "#Firefly", "kind": "event"}
            answer = await client.call_tool("memory_search", query)
            events = answer.structuredContent["matches"]
            assert sorted(e["occurred"][:10] for e in events) == ["2025-01-08", "2025-02-02"]
            assert all(set(e) == {"text", "path", "occurred", "excerpt", "kind"} for e in events)
            assert all("@" in e["path"] for e in events)
            decision = {"topic": "设计评审" if zh else "Design review"}
            result = await client.call_tool("decision_pattern", decision)
            (pattern,) = result.structuredContent["patterns"]
            assert pattern["total"] == 6
            assert "evidence" not in pattern and "reasons" not in pattern
            focus = pattern["focus"]
            focus["replies"] = ["异地" if zh else "Remote"]
            follow = await client.call_tool("decision_pattern", {**decision, "follow": focus})
            assert follow.structuredContent["patterns"][0]["counts"] == {
                ("视频" if zh else "Video"): 2
            }
            for args in (
                {"allow_sensitive": True},
                {"project_id": "private_arg"},
                {"limit": True},
                {"provider": "private_arg"},
                {"limit": 6},
                {"query": " "},
                {"query": "x" * 301},
                {"kind": "decision"},
                {"as_of": "private_arg"},
                {"workspace": "private_arg"},
            ):
                rejected = await client.call_tool("memory_search", {**query, **args})
                assert rejected.isError and "private_arg" not in rejected.model_dump_json()
            assert (await client.call_tool("memory_confirm", {"id": "bogus"})).isError
            focus["replies"] = ["private_arg"]
            bad = await client.call_tool("decision_pattern", {**decision, "follow": focus})
            assert bad.isError and "private_arg" not in bad.model_dump_json()


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path.resolve() / "test workspace"
    store = Store(str(root))
    pipeline = LearningPipeline(store)
    source = pipeline.register(SourceInput(name="demo", kind="document"))
    pipeline.approve(source["id"], expected_revision=1)
    run = pipeline.ingest(
        source["id"],
        IngestionInput(
            mode="journal",
            content=(ROOT / "docs/examples/atlas.en.md").read_text("utf-8"),
            expected_source_revision=2,
        ),
    )
    for item in run["items"]:
        store.confirm(item["memory_id"], [], 1)
    return store


def access(store, scope, project=None):
    path = issue(store.root, "client", [scope], project, 1)
    return Access(store.root, load_grant(path), path)


@POSIX
@pytest.mark.asyncio
async def test_live_revocation_and_no_database_writes(workspace):
    before = workspace.path.read_bytes()
    reader = access(workspace, "memory")
    with ReadStore(workspace.root, None, "memory").connect() as db:
        with pytest.raises(sqlite3.OperationalError):
            db.execute("DELETE FROM entries")
    async with stdio_client(parameters("--grant", str(reader.file))) as streams:
        async with ClientSession(*streams) as client:
            await client.initialize()
            assert [t.name for t in (await client.list_tools()).tools] == ["memory_search"]
            blocked = await client.call_tool("decision_pattern", {"topic": "Design review"})
            assert blocked.isError
            result = await client.call_tool("memory_search", {"query": "#Firefly", "limit": 1})
            assert len(result.structuredContent["matches"]) == 1
            reader.file.unlink()
            assert not (await client.list_tools()).tools
            assert (await client.call_tool("memory_search", {"query": "#Firefly"})).isError
            # A replacement with the same name must not unlock this running session.
            access(workspace, "memory")
            assert (await client.call_tool("memory_search", {"query": "#Firefly"})).isError
    assert workspace.path.read_bytes() == before


@POSIX
def test_isolation_and_visibility(workspace):
    store = workspace
    project = IdentityStore(store)
    pid = project.add(EntityInput(name="Kiln", kind="project"))["id"]
    project.confirm(pid, 1)

    def add(key, text, **options):
        row = store.add(Entry(key=key, content=text, **options))
        store.confirm(row["id"], [], 1)
        return row["id"]

    add("global", "pottery global")
    visible = add("local", "pottery permitted", entity_id=pid)
    store.add(Entry(key="candidate", content="pottery pending", entity_id=pid))
    add("secret", "pottery secret", entity_id=pid, sensitivity="sensitive")
    add("weak", "pottery weak", entity_id=pid, confidence=0.1)
    add("old", "pottery old", entity_id=pid, valid_until=datetime.now(UTC) - timedelta(days=1))
    reader = access(store, "memory", pid)
    assert [x["text"] for x in reader.call("memory_search", {"query": "pottery"})["matches"]] == [
        "pottery permitted"
    ]
    store.delete(visible, 2)
    assert reader.call("memory_search", {"query": "pottery"}) == {"matches": []}
    with pytest.raises(PermissionError):
        reader.call("decision_pattern", {"topic": "Design review"})


@POSIX
def test_decision_versions_scope_and_no_rationale(workspace):
    reader = access(workspace, "decisions")
    with pytest.raises(PermissionError):
        reader.call("memory_search", {"query": "#Firefly"})
    args = {"topic": "Design review"}
    rule = reader.call("decision_pattern", args)["patterns"][0]
    assert "Snow" not in str(rule)
    assert reader.call("decision_pattern", {"topic": "Design"}) == {"patterns": []}
    item = next(r for r in workspace.entries() if r["kind"] == "decision")
    workspace.delete(item["id"], 2)
    with pytest.raises(MemoryConflict):
        reader.call("decision_pattern", {**args, "follow": rule["focus"]})


@POSIX
def test_bad_grants_fail_closed(workspace):
    with pytest.raises(ValueError):
        issue(workspace.root, "../unsafe", ["memory"], None, 1)
    with pytest.raises(ValueError):
        issue(workspace.root, "client", ["memory"], None, 169)
    access_info = access(workspace, "memory")
    path = access_info.file
    with pytest.raises(FileExistsError):
        access(workspace, "decisions")
    path.chmod(0o644)
    with pytest.raises(PermissionError):
        load_grant(path)
    path.chmod(0o600)
    expired = access_info.grant.model_copy(
        update={"expires": datetime.now(UTC) - timedelta(seconds=1)}
    )
    path.write_text(expired.model_dump_json())
    with pytest.raises(PermissionError):
        load_grant(path)
    path.unlink()
    path.symlink_to(workspace.path)
    with pytest.raises(PermissionError):
        load_grant(path)


@POSIX
def test_no_migration_or_creation(tmp_path):
    root = tmp_path.resolve() / "empty"
    root.mkdir(mode=0o700)
    with pytest.raises(OSError):
        issue(root, "client", ["memory"], None, 1)
    assert not list(root.iterdir())
    path = root / "twin.sqlite3"
    path.touch(mode=0o600)
    with pytest.raises(PermissionError):
        issue(root, "client", ["memory"], None, 1)
    assert not path.read_bytes()

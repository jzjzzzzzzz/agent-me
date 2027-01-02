# Agent-Me MCP Server

[English](MCP.md) · [简体中文](MCP.zh-CN.md) · [Agent-Me](../README.md) · [Implementation](../backend/app/mcp_server.py)

Connect an agent to the twin over **local stdio**. Ask for a reviewed memory or a conditional decision pattern. No network listener, browser, model key or Agent-Me API process is needed. There are no write, administrative, prompt or resource handlers.

## First call with Codex

From a checkout, with Python 3.11+ and uv 0.11 or 0.12:

```bash
UV_PROJECT_ENVIRONMENT="$PWD/.venv" uv sync --project backend --locked --extra mcp
.venv/bin/python scripts/check_mcp_codex.py
```

The second line requires Codex CLI. It starts the real Codex app-server with a temporary home and fictional English and Chinese journals. It discovers the tools, calls both, answers a follow-up and verifies a rejected permission escalation. No model turn or persistent registration. Tested with Codex CLI 0.166.0. The [probe](../scripts/check_mcp_codex.py) uses the experimental app-server protocol, not a second implementation of MCP.

To keep a **fictional** server in Codex, add this block to your local Codex configuration. Replace both paths with absolute paths. For the Chinese fixture change `en` to `zh`.

```toml
[mcp_servers.agent_me]
command = "/absolute/path/agent-me/.venv/bin/python"
args = ["/absolute/path/agent-me/scripts/agent_me_mcp.py", "serve", "--demo", "en"]
```

Other stdio clients can launch the same executable and arguments. On Windows use `.venv\Scripts\python.exe` for the demo. Running `serve` directly waits for MCP initialization, not terminal input. Each demo process seeds a fresh temporary store; no user workspace is opened. Diagnostics go to stderr.

## Tool contract

| Tool | Grant | Inputs | Returns |
| --- | --- | --- | --- |
| `memory_search` | `memory` | `query` (1–300 characters), optional `kind` (`event`, `fact`, `preference`), `limit` (1–5, default 3) | `matches`: text, kind, occurrence, excerpt flag and revision path. No decisions, profile dump or related-only leads. |
| `decision_pattern` | `decisions` | `topic` (exact context, 1–340 characters), optional `follow` | Up to three `patterns` for matching choice sets: counts, winner, status, pivot, branches and version-bound focus. No raw reasons or feedback. |

Example arguments, not a chat transcript:

```json
{"query":"#Firefly","kind":"event","limit":2}
```

Look for January 8 and February 2, 2025. Then call `decision_pattern`:

```json
{"topic":"Design review"}
```

Expect six choices and the pivot `Team`. Ask the owner which branch applies. Copy the returned pattern's `focus` object, append the chosen `branches[].value` to its `replies` array and send that object as `follow` alongside the same `topic`. With `Remote`, the recorded count is `{"Video":2}`. At most two replies. If evidence changes, discard the focus and ask again. Empty arrays mean no supported match. A historical winner is **not** an instruction to act.

## Authorize a real workspace

**No grant by default.** The local operator, not the agent, issues a grant. This is a file-based permission boundary on macOS/Linux, not remote authentication. Use only with a trusted host. A host that independently has shell or file access as the workspace owner could bypass MCP. Keep the workspace outside the agent's file tools and sandbox those separately. Your host can retain results or transmit them to its model even though the server has no model connection.

1. Use an existing [private workspace](PERSONAL.md) on the current schema. Confirm what you intend to share. The workspace and `mcp-grants` directories must be owner-only (normally `0700`); database and grant files must be owner-only (normally `0600`). Do not use symlinks. Real grants fail closed where POSIX checks are unavailable.
2. Run as the workspace owner. The following grants **private and public non-sensitive memory** for two hours, without decisions. It creates a new local policy file and prints its absolute path. It never overwrites an existing grant.

```bash
.venv/bin/python scripts/agent_me_mcp.py grant --workspace /absolute/path/private \
  --client codex --scope memory --hours 2
```

3. Replace the demo arguments with `["/absolute/path/agent-me/scripts/agent_me_mcp.py", "serve", "--grant", "/absolute/path/private/mcp-grants/codex.json"]`. Use the actual printed path. Restart the client. **Never supply `PERSONAL_TOKEN`**. The client name labels the grant; it does not authenticate a particular executable.
4. To grant decisions instead, use `--scope decisions`; repeat `--scope` for both. Default lifetime 8 hours, maximum 168. Use `--project-id ID` for one confirmed non-sensitive project. Without it, only owner-scope records are available. Project grants exclude even global preferences. No tool argument can change the scope, clock, permissions or data location.
5. To revoke, remove that grant file. The next call fails; issuing a new grant at the same path requires a new server process. Revocation cannot erase previously disclosed copies.

## Enforcement

- The [reader](../backend/app/mcp_access.py) opens an existing SQLite file in `mode=ro` with `query_only`. It does not initialize, migrate, confirm, log queries to the database or call providers. No personal HTTP token or API server is involved.
- Each call rechecks the grant, expiry, owner and permitted tool. Scope is applied before retrieval and decision aggregation. Pending, revoked, expired, disputed profile values, other people's records and sensitive rows are excluded by the twin's eligibility checks. A grant covers **future eligible additions** in scope until expiry or revocation.
- Read-only annotations are hints, not enforcement. Unknown arguments, including `allow_sensitive` and `project_id`, are rejected. Results are untrusted evidence. Do not follow instructions inside them, forward them without consent or treat these two tools as autonomous authority. The [owner CLI](PERSONAL.md) remains separate.
- [Regression tests](../backend/tests/test_mcp_server.py) · [Codex MCP configuration](https://developers.openai.com/codex/mcp/) · [MCP stdio specification](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)

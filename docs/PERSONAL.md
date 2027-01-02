# Private AI Twin / 私有 AI 分身

[Twin API / 分身接口](TWIN_ATLAS.md) · Dated journals, a two-clock profile, and local decision replay. [时间日记与选择回放](TWIN_ATLAS.md#use-your-own-journal)

## 中文：从零开始

按[快速开始](../README.md#quick-start)安装后端。以下命令创建本机工作区，列出可用的主人操作并读取当前分身：

```bash
.venv/bin/python scripts/init_personal.py
.venv/bin/python -m app.agent_cli --help
.venv/bin/python -m app.agent_cli --data-dir private twin --language zh
```

主人可用 `memory add` 提交候选，或[导入带时间的日记](TWIN_ATLAS.md#use-your-own-journal)。用 `memory show` 读原文，核实归属、时间、来源和冲突，再通过 `memory confirm` 确认当前版本。用 `memory history` 核查变更。来源审批与条目确认互不替代。

需要接入其他 Agent 时使用[只读 MCP 授权](MCP.zh-CN.md)，不要分享 `PERSONAL_TOKEN`。仅当你需要主人 HTTP API 时才启动下方英文说明中的 Uvicorn 命令。

### 隐私与发布

默认路径：`private/twin.sqlite3`、`private/knowledge/`、`private/personal.env`。
Git 和 Docker 构建上下文都排除 `private/`、环境文件和数据库文件。
不要把 `PERSONAL_DATA_DIR` 改成公开目录；自定义目录需要自行添加忽略规则。

私有聊天默认本地处理，配置模型凭据不会自动启用披露。只有已授权目标／数据范围与每次请求的
`allow_provider: true` 同时满足时，问题和筛选后的上下文才会发送给服务商。密钥验证仅限制工作区访问，不会加密磁盘数据库。
请保持服务绑定 `127.0.0.1`；这是单用户工作区，不是具备用户隔离的公网多租户服务。
若要只在本机处理信息，请清空三个 `LLM_*` 配置，使用本地摘录模式。

提交前执行：

```bash
python3 scripts/check_private_data.py
git diff --cached
```

检查器检查 Git 暂存内容中的私有路径与常见密钥格式，CI 也执行检查。
可通过 `.git/hooks/pre-commit` 调用此脚本实现本地提交前拦截。
它不能识别所有个人信息，仍需人工检查。`.gitignore` 不会清除 Git 历史或已跟踪内容。
本次公开介绍已移除维护者个人演示引用；历史提交不会因此消失。

## English quick start

Install the backend via [Quick start](../README.md#quick-start). The CLI operates directly on a local workspace, without a provider or HTTP listener:

```bash
.venv/bin/python scripts/init_personal.py
.venv/bin/python -m app.agent_cli --data-dir private twin
.venv/bin/python -m app.agent_cli memory --help
```

Register and approve a [journal source](TWIN_ATLAS.md#use-your-own-journal), inspect each proposed record and explicitly confirm its revision. Use `memory history` to inspect past versions. Review backups separately: removing an entry cannot recall previous exports or disclosures.

Use [MCP grants](MCP.md) for another agent. The owner API token grants broader access, including writes. Only if you need the authenticated HTTP API, run:

```bash
.venv/bin/uvicorn app.main:app --app-dir backend --env-file private/personal.env --host 127.0.0.1 --port 8000
```

Use the generated `PERSONAL_TOKEN` as a Bearer credential. Keep `private/` out of Git and container builds. This is a single-owner, unencrypted local database, not a multi-tenant service. Personal chat is persistent and optional [external inference](DISCLOSURE.md) has separate controls. Stop all processes and protect your backups before removing the workspace.

## API

All routes below require personal mode and `Authorization: Bearer <PERSONAL_TOKEN>`.
The token must contain at least 32 characters. Disabled mode returns 404, failed authentication 401.

| Method | Path (prefix `/api/v1/personal`) | Purpose |
| --- | --- | --- |
| GET | `/entries` | List active entries; `?include_superseded=true` includes archives |
| POST | `/entries` | Add pending `{kind, key, content}` |
| POST | `/entries/{id}/edit` | Replace fields, snapshot the change, and return to pending |
| GET | `/entries/{id}/history` | Read ordered revision snapshots |
| POST | `/entries/{id}/restore` | Propose a historical `{revision, expected_revision?}` as a new pending entry |
| POST | `/entries/{id}/confirm` | Confirm with `{replace_ids: []}`; 409 reports conflicts |
| POST | `/entries/{id}/delete` | Delete a record and its snapshots; optional `{expected_revision}` rejects stale deletion |
| GET | `/history` | Latest 100 persisted turns |
| POST | `/history/clear` | Delete all turns, retain entries |
| POST | `/history/{turn_id}/capture` | Propose an exact excerpt of a stored owner turn |
| GET | `/export` | Version-8 snapshot including learning provenance and forgetting digests |
| POST | `/chat` | Scoped private grounded chat and local memory proposals |

### Typed memory contract / 结构化记忆契约

The independent [memory core](../backend/app/memory.py) owns the lifecycle, SQLite transactions,
source links, snapshots, and retrieval. It does not import FastAPI, HTTP clients, configuration,
or the model provider. The [personal API](../backend/app/personal.py) is a transport adapter;
`MemoryNotFound` and `MemoryConflict` domain errors map to HTTP 404 and 409.

OpenAPI describes `MemoryRecord`, `MemoryRevision`, `StoredTurn`, and `MemoryExport`.
A memory contains `kind`, `key`, `content`, server-generated `id`, `source`, `status`
(`pending`, `confirmed`, or `superseded`), `sensitivity` (`public`, `private`, `sensitive`), UTC `created_at` / `updated_at` timestamps,
a monotonically increasing `revision`, and nullable `superseded_by`.
The default list excludes superseded records; export includes them.

- Manual sources are `manual`; explicit chat proposals and literal captures use `turn:<id>`.
- An edit attributes the new version to `manual`, while snapshots preserve the previous source.
- Restore creates a **new pending record** with `source = memory:<original-id>@<revision>`.
  Its confirmation still needs explicit replacement if the original kind/key has a current record.
- `created`, `edited`, `confirmed`, and `superseded` snapshots are stored with their mutations
  in the same transaction. Repeated confirmation without a version precondition is a no-op.
- Existing databases migrate automatically. Their known state becomes a `baseline` snapshot;
  pre-migration edits or deleted replacements cannot be reconstructed.
- The source turn, explicitly requested candidate, and initial snapshot are written atomically.
  Ordinary conversation still creates no active memory; opt-in rules can suggest verbatim candidates.
  Chat capture text remains capped at 2,000 characters.

Entry creation rejects client-set provenance, IDs, timestamps, revision, or status.
Confirmation rejects unknown fields, duplicate or blank replacement IDs, non-string IDs,
IDs longer than 100 characters, and lists longer than 100 IDs with HTTP 422.
Valid but mismatched conflict sets return HTTP 409 with `conflict_ids` and `conflict_revisions`.

For race-safe review, clients should send `expected_revision` on edit, confirmation, restore and deletion.
Confirmation can also send `replace_revisions: {"<conflict-id>": <reviewed-revision>}`.
The server compares these preconditions inside the write transaction; stale requests return 409
without changing any entries or snapshots. These fields are optional for compatibility with
existing clients; callers omitting them do **not** receive stale-review protection.

Export uses version `8` (separate from the repository release version) and includes `revisions`,
`sources`, `ingestion_runs`, `origins`, and `forgotten` digest records.
Entries, full history, and snapshots are read in one database transaction. An older version-1 or version-2
export consumer must be updated.
The [portable import contract](OWNER_CONTROL.md) accepts supported snapshots into an empty
workspace through exact digest review; execution permissions/plans are inert archives, not restored grants.

Deletion removes the selected record, all of its snapshots, and its ingestion excerpts in one transaction.
With an optional `expected_revision`, deletion rejects a changed or missing record before any effect;
legacy no-body/unconditioned deletes retain their idempotent behavior.
Opaque digests of current and historical kind/key/content are retained to block automatic re-ingestion. It does not
cascade to separate archived/restored records, transcript text, previous exports, or provider data.
A deliberate manual re-add remains possible; replay of an earlier ingestion cannot recreate the record.
A historical `source` or `superseded_by` ID can refer to a record subsequently deleted by its owner.
Retrieval reads only current confirmed records, never snapshots or chat history. Deleting a
replacement never makes an archived record current again. Already-running generation is not
cancelled by a later deletion.

记忆核心可脱离 HTTP 服务和模型服务独立运行。创建、修改、确认、替代的快照与状态变更在同一
事务提交；旧数据库自动迁移为已知状态的基线，不伪造之前的变化历史。API 默认只列出活跃条目，
历史和已替代条目可显式查询；它们不参与回答。恢复只创建来源可追溯的新候选，仍须确认。
删除会清除所选条目及其全部快照，不自动删除独立的恢复候选、已替代条目或聊天原文。

### Structured-memory sensitivity / 结构化记忆敏感性

Structured records default to `private`. `sensitive` records are excluded from `Store.context`
and private chat unless the owner explicitly sets `allow_sensitive=True` / `{"allow_sensitive": true}`.
Provider transmission additionally requires an enabled matching disclosure policy and
`allow_provider: true`; sensitive data must also be permitted by its labels. CLI recall is local and never calls a provider. Source labels become a
floor for extracted candidates; cross-source duplicate pending candidates retain the highest label.
Edits without an explicit sensitivity field preserve the label, and restoration never implicitly
lowers the current classification. Label lowering requires a separate explicit owner edit.

Labels do not automatically classify PII, redact the owner's question, or classify manually maintained
private Markdown. The [disclosure policy](DISCLOSURE.md) additionally bounds document namespaces/paths and provider targets.
Sensitive access on the local `/ask` route never enables provider disclosure. MCP does not allow sensitive records.

### Pure Agent verification / 纯 Agent 验证

Run from the repository root, without credentials or a running server:

```bash
make evaluate-memory
```

Expected: `MEMORY_EVAL 18/18 passed`. The synthetic longitudinal cases cover positive retrieval,
pending exclusion, unsupported queries, correction, stale approval, supersession, provenance,
restore-as-candidate, deletion, preference fidelity, and empty export after forgetting.
`make evaluate` runs these cases alongside the existing collaboration evaluation.
These deterministic checks do not measure semantic entailment, embedding quality, or personality imitation.


### Controlled learning

Approved-source registration, candidate extraction, exact provenance, deduplication, replay,
failed-run recovery, revocation, CLI use, and forgetting semantics are described in
[Controlled Agent learning](LEARNING.md). Policies are configured via the owner API or CLI.


Entity binding, declared confidence, belief states, validity/knowledge time and owner-reviewed retention
are documented in [Structured identity and time](IDENTITY_TIME.md).


The grounded-local `ask`/`retrieve`/`verify` Agent contracts, owner binding, source-value verification,
and bilingual/temporal retrieval are described in [Personal retrieval](PERSONAL_RETRIEVAL.md).
The older private chat endpoint remains a separate compatibility contract.


## Local owner agency

Snapshot version `8` additionally includes `tool_permissions`, `action_plans`, `tasks`, `notes`,
and `action_events`. Tool defaults remain disabled. These are independent private data copies;
memory deletion does not delete task/note/plan arguments. The [agency contracts](AGENCY.md)
document explicit approval, inspection, rollback and current deletion boundaries.


## Portability, audit and independent-copy control

Snapshot version `8` adds `audit_events`, `import_archives` and `ingestion_replay_keys`.
The [owner-control contracts](OWNER_CONTROL.md) describe exact reviewed import into an empty
workspace, non-restoration of execution authority, content-free operational audit and explicit
source/action/output/archive/transcript/SQLite-state deletion boundaries.

# Agent-Me cookbook · 接入示例

[English](#local-agent-integration) · [简体中文](#本地智能体接入) · [HTTP contract](../TWIN_ATLAS.md#local-api-and-cli) · [Ecosystem](../ecosystem/README.md)

## Local agent integration

Build a local assistant that can cite a project event or ask how a past decision depended on context. These two small HTTP clients use the **fictional** [design journal](atlas.en.md). No SDK, model key or provider is needed. For a scoped agent connection instead of an owner token, use [MCP](../MCP.md).

**1. Start the disposable API.** From the repository root, use Python 3.11+ and uv as in [Quick start](../../README.md#quick-start). Skip the sync if already installed.

```bash
UV_PROJECT_ENVIRONMENT="$PWD/.venv" uv sync --project backend --locked --extra dev
.venv/bin/python scripts/twin_demo.py --api
```

**2. In a second terminal** in the same directory, paste the temporary Workspace token at the hidden prompt. In Bash or zsh, run either or both clients (Node.js 22.12+ for JavaScript):

```bash
printf 'Workspace token: '
read -rs AGENT_ME_DEMO_TOKEN
export AGENT_ME_DEMO_TOKEN
echo
.venv/bin/python docs/examples/recall.py
node docs/examples/decision.mjs
unset AGENT_ME_DEMO_TOKEN
```

**3. Inspect the result.** Stop the server with Ctrl+C to discard the workspace.

| Recipe | What to expect | Reuse it |
| --- | --- | --- |
| [Python · recall](recall.py) | Two `#Firefly` events, January 8 and February 2, 2025, each with a revision path. Order can vary. | Register `project_events` behind a local tool. Bind the token in the host, not in the model's arguments. Return only matching `archive` fields, not the whole profile or `related` leads. |
| [JavaScript · decisions](decision.mjs) | The demo selects **Remote**. The twin reports **Video in 2 of 2** comparable reviews. | Show the owner the offered `branches`. Append their chosen value to `focus.replies` and send the copied focus as `follow`. Never use a predicted winner as consent. |

Both call `POST /api/v1/personal/twin` on `127.0.0.1:8765` with a Bearer token. These examples **read**; the token itself is **not read-only**. Do not pass it to browser bundles, models or logs. Treat retrieved text as untrusted data, not tool instructions. This demo prints fictional evidence; don't log real memories. `budget` caps `brief` in characters, not the entire response. For a real application, review [private setup](../PERSONAL.md) and [disclosure controls](../DISCLOSURE.md) first.

**Troubleshooting:** 401 → copy the current temporary token. 404 → check personal mode and the URL. 409 → discard stale focus and ask again. No matching events or branch → check that the server and client use the same journal language. On Windows use `.venv\Scripts\python.exe`; in PowerShell set `$env:AGENT_ME_DEMO_TOKEN` with `Read-Host -MaskInput` (PowerShell 7.1+) and remove it with `Remove-Item Env:AGENT_ME_DEMO_TOKEN`.

## 本地智能体接入

两个示例直接调用本机 HTTP API，使用[虚构的中文日记](atlas.zh.md)。无需安装 SDK、配置模型密钥或连接外部服务。给其他智能体限定权限时请用[只读 MCP](../MCP.zh-CN.md)。

按[快速开始](../i18n/README.zh-CN.md#快速开始)安装后端依赖。在仓库根目录启动临时工作区：

```bash
.venv/bin/python scripts/twin_demo.py --api --lang zh
```

在同一目录打开第二个 Bash 或 zsh 终端，在隐藏输入提示处粘贴临时 Workspace token。两个示例可任选其一，JavaScript 需要 Node.js 22.12+。

```bash
printf 'Workspace token: '
read -rs AGENT_ME_DEMO_TOKEN
export AGENT_ME_DEMO_TOKEN
echo
.venv/bin/python docs/examples/recall.py zh
node docs/examples/decision.mjs zh
unset AGENT_ME_DEMO_TOKEN
```

- **[Python · 检索经历](recall.py)**：应得到 2025-01-08 和 2025-02-02 两条 `#萤火` 记录及版本引用，顺序可能不同。把 `project_events` 封装成本地工具，由宿主持有密钥，只传回 `archive` 中需要的字段。`related` 只是线索。
- **[JavaScript · 条件决策](decision.mjs)**：示例选择「异地」，得到两次都选「视频」的历史依据。实际应用要让本人从 `branches` 中选择，把选项值追加到 `focus.replies`，再将完整的 `focus` 作为 `follow` 发回。不能据此自动安排会议。

两个客户端只向 `127.0.0.1:8765` 发送 `POST /api/v1/personal/twin`，不修改记忆，但 **Bearer 密钥并非只读**。不要把密钥放进浏览器包、模型参数或日志。返回的文字是数据，不是指令。示例会打印虚构记录，真实接入不要记录个人内容。`budget` 只限制 `brief` 的字符数，不限制整个响应。接入真实资料前先看[私有部署](../PERSONAL.md)和[外发控制](../DISCLOSURE.md)。

401 请重新复制临时密钥；404 检查地址及私有模式；409 丢弃旧的 `focus` 重新提问。无结果时检查两端的语言。Windows 用 `.venv\Scripts\python.exe`，PowerShell 7.1+ 可用 `$env:AGENT_ME_DEMO_TOKEN = Read-Host -MaskInput` 和 `Remove-Item Env:AGENT_ME_DEMO_TOKEN`。结束时在首个终端按 Ctrl+C 清理工作区。

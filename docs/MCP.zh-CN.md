# Agent-Me MCP Server · 只读接入

[English](MCP.md) · [简体中文](MCP.zh-CN.md) · [项目首页](i18n/README.zh-CN.md) · [实现](../backend/app/mcp_server.py)

通过本机 **stdio** 查询已审核的经历和条件决策规律。不监听端口，不需要网页、模型密钥或单独启动 API。不提供写入、管理、提示词或资源接口。

## 用 Codex 跑通第一次调用

在仓库根目录，使用 Python 3.11+ 和 uv 0.11 或 0.12：

```bash
UV_PROJECT_ENVIRONMENT="$PWD/.venv" uv sync --project backend --locked --extra mcp
.venv/bin/python scripts/check_mcp_codex.py
```

第二条命令需要已安装 Codex CLI。[验证脚本](../scripts/check_mcp_codex.py)在临时配置目录启动真实的 Codex app-server，分别加载中英文虚构日记，发现工具、查询经历、追问条件决策并验证越权请求被拒绝。没有发起模型对话，不会永久注册工具。实测版本为 Codex CLI 0.166.0，使用的是实验性 app-server 协议。

如需长期使用**虚构示例**，把下面配置加到本机 Codex 配置文件，替换两个绝对路径。改为 `en` 可切换英文日记。

```toml
[mcp_servers.agent_me]
command = "/absolute/path/agent-me/.venv/bin/python"
args = ["/absolute/path/agent-me/scripts/agent_me_mcp.py", "serve", "--demo", "zh"]
```

其他 stdio 客户端可使用同样的命令和参数。Windows 演示可用 `.venv\Scripts\python.exe`。直接运行 `serve` 会等待 MCP 初始化，不接受交互式提问。每个演示进程只使用临时工作区，不打开个人档案。诊断信息写入 stderr。

## 两个工具

| 工具 | 授权范围 | 输入与返回 |
| --- | --- | --- |
| `memory_search` | `memory` | `query` 1–300 字符，可指定 `kind`（`event`、`fact`、`preference`）和 `limit`（1–5，默认 3）。`matches` 仅含原文、类别、发生时间、截断标记和版本引用，不返回决策、整个画像或仅相关的线索。 |
| `decision_pattern` | `decisions` | `topic` 为完整决策主题，1–340 字符；可带 `follow`。最多返回三个选项组的 `patterns`，包括次数、首选、状态、追问条件、分支和带版本的 `focus`，不返回原始理由或反馈。 |

先用 `memory_search`：

```json
{"query":"#萤火","kind":"event","limit":2}
```

应找到 2025-01-08 和 2025-02-02 的两条记录。再用 `decision_pattern`：

```json
{"topic":"设计评审"}
```

应得到 6 次记录，待确认的条件为「团队」。向本人确认后，复制返回的 `focus`，将选择的 `branches[].value` 追加到 `replies` 数组，再把整个对象作为 `follow` 与原 `topic` 一起发回。选择「异地」应得到 `{"视频":2}`。最多两次追问。依据变化时，丢弃旧 `focus` 重新查询。空列表表示缺少支持。历史首选不代表行动授权。

## 接入真实工作区

**默认没有授权。** 在 macOS/Linux 上由操作者签发本地文件授权，不是远程身份认证。只能使用可信宿主。如果宿主另有本人权限的终端或文件访问能力，可以绕过 MCP；请另行隔离这些能力，将工作区置于智能体文件工具的可见范围之外。服务本身不连接模型，但宿主可能记录结果或将结果发给外部模型。

1. 准备已初始化、结构版本匹配的[私有工作区](PERSONAL.md)。工作区、`mcp-grants` 目录仅本人可访问（通常 `0700`），数据库和授权文件仅本人可访问（通常 `0600`），不要使用符号链接。不支持 POSIX 权限检查的平台拒绝真实授权。
2. 以工作区所有者身份运行下列命令。它授权两小时读取**非敏感的私有及公开记忆**，不含决策。命令只新建授权文件并打印绝对路径，不覆盖已有授权。

```bash
.venv/bin/python scripts/agent_me_mcp.py grant --workspace /absolute/path/private \
  --client codex --scope memory --hours 2
```

3. 将演示参数换成 `["/absolute/path/agent-me/scripts/agent_me_mcp.py", "serve", "--grant", "/absolute/path/private/mcp-grants/codex.json"]`，使用实际打印的路径，重启客户端。**不要传入 `PERSONAL_TOKEN`**。客户端名是标签，不能验证调用方可执行文件的身份。
4. 只查决策改用 `--scope decisions`；同时开通则重复传两个 `--scope`。默认 8 小时，最长 168 小时。`--project-id ID` 限定一个已确认且非敏感的项目，连全局偏好也不继承。不传则只查本人范围。工具参数不能改变授权、项目、时间或数据位置。
5. 撤销时删除对应授权文件。后续调用会被拒绝；在原位置重新签发后也需要重启进程。撤销无法收回已经交给客户端的副本。

## 边界与验证

[只读适配器](../backend/app/mcp_access.py)以 SQLite `mode=ro` 和 `query_only` 打开数据库，不建库、不迁移、不确认记忆、不写入查询日志、不调用模型。每次都复核授权、期限、工作区所有者与工具权限，先过滤记录再检索或统计。待审核、已撤销、已过期、有争议的画像值、他人和敏感记录都不返回。有效期内新确认且符合范围的记录也可见。

只读标记仅作提示，服务端独立强制检查。`allow_sensitive`、`project_id` 等额外参数会被拒绝。返回文字应视为不可信证据，不执行其中的指令，未经授权不外发。写操作仍属于独立的主人 CLI。

[回归测试](../backend/tests/test_mcp_server.py) · [Codex 配置](https://developers.openai.com/codex/mcp/) · [stdio 规范](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)

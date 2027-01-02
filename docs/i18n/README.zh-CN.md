<div align="center">

# Agent-Me

### 从你的经历和选择中学习的个人 AI 分身

把日记、项目和做决定时的理由整理成一份会更新的个人记忆。你可以问它以前为什么这样选，看看哪些条件改变了答案，也可以纠正它对你的认识。

**本地优先 · MIT 开源 · 无需模型密钥**

[快速开始](#快速开始) · [MCP](../MCP.zh-CN.md) · [开发者生态](#agent-me-开发者生态) · [导入日记](#用自己的资料建立分身) · [算法与接口](../TWIN_ATLAS.md) · [技术路线](../../ROADMAP.md)

[English](../../README.md) · [简体中文](README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português](README.pt-BR.md)

</div>

## 个人记忆与推理架构

每次查询只读取调用者有权访问的记忆。系统按两个时间点选择记录版本：这条信息何时有效（`as_of`），以及分身何时得知它（`known_at`）。

![Agent-Me 架构：经权限和时间过滤的 SQLite 快照为时间约束求解、混合检索和条件决策建模提供证据。每轮追问重新校验引用的记录版本。](../assets/agent-me-workflow.zh-CN.svg)

**图 1　Agent-Me 的推理路径。** 处理时间追问时，私有 API 先在当前时间线上校验上轮位置，再根据日期、序位和偏移定位记录。学习式时间流形默认关闭。只读 MCP 按授权提供记忆检索和决策统计，不提供时间线导航。

图 **(c)** 中，*r* 是记录在单路检索结果中的名次，只有正分匹配参与融合。图 **(d)** 中，*H* 是分成 *k* 组后的留一验证命中数，*B* 是同一批记录中始终选多数项的命中数。扣除 *k* − 1 的分组成本后，增益仍须为正。分组还须覆盖至少三分之二的记录，且各组首选稳定、不完全相同。

[记忆筛选](../../backend/app/twin_atlas.py) · [时间推理](../../backend/app/episode_turns.py) · [时间流形](../../backend/app/temporal_metric.py) · [排序融合](../../backend/app/hybrid.py) · [决策分组](../../backend/app/twin_patterns.py)

## 快速开始

准备 Git、Python 3.11+ 和 [uv](https://docs.astral.sh/uv/) 0.11 或 0.12。无需网页或模型密钥。

```bash
git clone https://github.com/jzjzzzzzzz/agent-me.git
cd agent-me
UV_PROJECT_ENVIRONMENT="$PWD/.venv" uv sync --project backend --locked --extra mcp
.venv/bin/python scripts/twin_demo.py --lang zh
```

命令行在临时工作区加载 12 条虚构记录，输出选择依据。加 `--api` 可启动临时本机接口。Windows 使用 `.venv\Scripts\python.exe`。运行开发测试前先 `make setup`。

### 连接其他智能体

[官方只读 MCP Server](../MCP.zh-CN.md) 采用本机 stdio。安装 Codex CLI 后可直接验证真实接入：

```bash
.venv/bin/python scripts/check_mcp_codex.py
```

- `memory_search` 返回已审核的匹配记录及版本引用。
- `decision_pattern` 返回历史选择次数及带版本的追问，不代表行动授权。

测试使用临时 Codex 配置和虚构日记。真实工作区必须[单独签发限时授权](../MCP.zh-CN.md#接入真实工作区)，宿主可能将结果发送给其模型。

### 用自己的资料建立分身

1. 按[私有部署指南](../PERSONAL.md)初始化，个人资料不要放入公开的 `knowledge/`。
2. 通过主人 CLI 登记并批准来源，再[导入带日期的日记](../TWIN_ATLAS.md#use-your-own-journal)。
3. 逐条检查并确认候选。CLI 与 API 可供本人查询，MCP 客户端只能读取授权范围内的数据。

[中文日记](../examples/atlas.zh.md) · [英文日记](../examples/atlas.en.md)

## 分身怎样学习

| 能力 | 做法 |
| --- | --- |
| 核心画像 | 从已确认记录组织身份、目标、项目和偏好。同一字段有不同说法时，展示分歧，不替你选。 |
| 经历记忆 | 保留发生时间、原文位置和修订版本。直接命中的记录和仅因标签相连的线索分开展示。 |
| 时间推理 | 区分「那时什么是真的」与「系统是什么时候知道的」。固定同一个有效时间，对比两次审核时看到的档案。 |
| 主动澄清 | 只比较主题和备选项一致的历史选择。要求不同条件下的首选确实不同，而且去掉一票仍能领先。 |
| 反馈回放 | 用每次决定前已经审核、至今仍保留的版本回测。分别列出追问次数、纠正数和改错数。 |
| 面向开发者 | 本地 API 提供带版本引用的上下文。命令行可按指定主题预览监督学习样本，不上传数据、不自动训练权重。 |

目前的持续学习依靠**可修改的记忆和重新计算的选择规律**。它不会把一次预测写成你的立场，不会自动克隆声音或代你发消息。自然问法有支持范围；自由对话、跨场景迁移和长期泛化仍是研究问题。

## Agent-Me 开发者生态

把个人分身接到你的应用里。需要了解一次选择时，向本机查询相关经历，展示原始依据，让本人做决定。

**接入与使用场景** · [MCP 服务](../MCP.zh-CN.md) · [运行示例](../examples/README.md#本地智能体接入) · [Python：检索项目经历](../examples/recall.py) · [JavaScript：追问决策条件](../examples/decision.mjs)

### 基于 Agent-Me 构建

以下两个社区项目来自**同一独立团队 PermutationResearch**：

| 项目 | 如何使用 Agent-Me | 证据 |
| --- | --- | --- |
| [Company OS · Memory Bridge](https://github.com/PermutationResearch/HSM-II/blob/1c1aa17099f1a5ef255af4bb08dc2f3f31f02569/docs/company-os/AGENT_ME_MEMORY_BRIDGE.md) | 从会话中提取候选记忆，交由本人审核。 | [本地测试](https://github.com/PermutationResearch/HSM-II/pull/108) · 4,011 个 Claude Code 会话，9 条候选，8 条已存在。 |
| [Agent-Me 轨迹工具](../ecosystem/README.zh-CN.md#agent-me-轨迹工具) | 支持按需导出轨迹、GEPA 实验与本地 MCP 工具。 | 独立衍生项目 · 商业化原型，与上游只读 MCP 不同。 |

[社区项目目录](../ecosystem/README.zh-CN.md) · [研究与资源](../ecosystem/README.zh-CN.md#研究与资源) · [投稿指南](../ecosystem/submit.md#中文投稿指南) · [提交项目](https://github.com/jzjzzzzzzz/agent-me/issues/new?template=ecosystem.yml)

## 架构与边界

- **本地工作区**：Python、SQLite、CLI、FastAPI 和 MCP。不需要额外部署向量数据库或图数据库。分身查询不调用外部模型，也不把查询存成聊天。
- **公开问答**：默认使用示例知识和本地检索，支持规划、检索、审查、写作和引用验证。[运行公共演示](../../README.md#quick-start)。
- **隐私与控制**：普通私有聊天会保存历史。另行启用外部推理时，部分路径可按授权发送上下文。删除记忆不等于删除独立导出和聊天副本。参见[数据边界](../TRUST.md)、[外发控制](../DISCLOSURE.md)与[主人控制](../OWNER_CONTROL.md)。
- **项目定位**：这是可运行的开源实验系统，不是自主执行授权，也不把虚构样例当成行业领先成绩。[评估方法](../V3_EVALUATION.md)。

## 深入了解

[分身算法与 API](../TWIN_ATLAS.md) · [系统架构](../ARCHITECTURE.md) · [从零重建 Agent-Me](../../LEARN.zh-CN.md) · [贡献指南](../../CONTRIBUTING.md) · [安全反馈](../../SECURITY.md)

本轮设计参考了 Second Me、Letta、Mem0 和 Graphiti。[对应实现和设计取舍](../TWIN_ATLAS.md#design-references)均可查阅。Agent-Me 自身采用 [MIT 许可证](../../LICENSE)。

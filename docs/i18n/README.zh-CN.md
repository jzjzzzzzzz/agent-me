<div align="center">

# Agent-Me

### 从你的经历和选择中学习的个人 AI 分身

把日记、项目和做决定时的理由整理成一份会更新的个人记忆。你可以问它以前为什么这样选，看看哪些条件改变了答案，也可以纠正它对你的认识。

**本地优先 · MIT 开源 · 无需模型密钥**

[快速开始](#快速开始) · [开发者生态](#agent-me-开发者生态) · [导入日记](#用自己的资料建立分身) · [算法与接口](../TWIN_ATLAS.md) · [技术路线](../../ROADMAP.md)

[English](../../README.md) · [简体中文](README.zh-CN.md) · [繁體中文](README.zh-TW.md) · [日本語](README.ja.md) · [한국어](README.ko.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · [Português](README.pt-BR.md)

</div>

## 换成这一次，我会怎么选？

独立设计师林遥做过六次设计评审，三次见面，三次视频。单看次数，两种方式打成平手。翻开她的[设计日记](../examples/atlas.zh.md)，有个差别值得追问。

> **你**：设计评审怎么选？<br>
> **Agent-Me**：这次团队在同一座城市，还是分散在异地？<br>
> **你**：同城。<br>
> **Agent-Me**：同城的四次评审里，你有三次选了当面。

打开「依据与例外」，还能看到剩下那一次：**大雪封路，改用摄像头看成品。** 如果一开始就问「设计评审，那如果团队是异地呢？」，系统能直接找到两次视频评审，不必再问团队在哪儿。

![分身记忆页面，展示林遥的六次选择及团队地点对选择的影响](../assets/atlas-zh.png)

林遥是虚构人物。上面是对实际操作的简写，展示的是历史记录和条件统计，不是对真人决策的准确率承诺。

## 快速开始

### 先跑一个临时分身

准备 Git、Python 3.11+ 和 [uv](https://docs.astral.sh/uv/) 0.11 或 0.12。网页另需 Node.js 22.12+ 和 npm。

```bash
git clone https://github.com/jzjzzzzzzz/agent-me.git
cd agent-me
UV_PROJECT_ENVIRONMENT="$PWD/.venv" uv sync --project backend --locked --extra dev
.venv/bin/python scripts/twin_demo.py --lang zh
```

想亲自切换条件、查看原文，继续运行：

```bash
(cd frontend && npm ci && npm run build)
.venv/bin/python scripts/twin_demo.py --lang zh --web
```

打开 [127.0.0.1:8765](http://127.0.0.1:8765)，切换到简体中文，用终端打印的临时密钥解锁，点击 **我的分身**。示例会在临时工作区放入 12 条虚构记录，按 Ctrl+C 结束并清理。Windows 下将 Python 路径换成 `.venv\Scripts\python.exe`。

### 用自己的资料建立分身

1. **建立私有工作区。** 按[部署指南](../PERSONAL.md)初始化。公开知识库 `knowledge/` 只应放允许公开的资料。
2. **导入经历。** 在审核工作台登记来源并授权，选择「时间日记」，导入 Markdown。也可以在档案中新增记忆，或从私有聊天摘取一句自己的话。
3. **逐条确认。** 核对原文、对象、时间和冲突。未确认的候选不会参与分身判断。
4. **查看依据。** 关闭审核工作台，启用记忆后打开「我的分身」。输入「我做什么工作？」、项目标签或反复出现的决策主题。
5. **让分身跟上变化。** 填写这次实际选择和理由，确认后再打开分身。你可以看见一个旧规律何时不再成立。

```text
## 2025-01-08T14:00+08:00
- 事实 identity.role: 独立设计师
- 偏好 response.style: 先给结论，再列一个反例。
- 经历: 在社区工坊做了第一版纸样。 #萤火
- 选择: 设计评审 | 当面,视频 | 团队=同城 | 当面 | 需要在同一束光下比较釉色。
```

[中文日记样例](../examples/atlas.zh.md) · [英文日记样例](../examples/atlas.en.md) · [字段、时间范围和导入规则](../TWIN_ATLAS.md#use-your-own-journal)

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

**接入与使用场景** · [运行示例](../examples/README.md#本地智能体接入) · [Python：检索项目经历](../examples/recall.py) · [JavaScript：追问决策条件](../examples/decision.mjs)

### 基于 Agent-Me 构建

以下两个社区项目来自**同一独立团队 PermutationResearch**：

| 项目 | 如何使用 Agent-Me | 证据 |
| --- | --- | --- |
| [Company OS · Memory Bridge](https://github.com/PermutationResearch/HSM-II/blob/1c1aa17099f1a5ef255af4bb08dc2f3f31f02569/docs/company-os/AGENT_ME_MEMORY_BRIDGE.md) | 从会话中提取候选记忆，交由本人审核。 | [本地测试](https://github.com/PermutationResearch/HSM-II/pull/108) · 4,011 个 Claude Code 会话，9 条候选，8 条已存在。 |
| [Agent-Me 轨迹工具](../ecosystem/README.zh-CN.md#agent-me-轨迹工具) | 支持按需导出轨迹、GEPA 实验与本地 MCP 工具。 | 独立衍生项目 · 商业化原型，非本仓库功能。 |

[社区项目目录](../ecosystem/README.zh-CN.md) · [研究与资源](../ecosystem/README.zh-CN.md#研究与资源) · [提交项目](https://github.com/jzjzzzzzzz/agent-me/issues/new?template=ecosystem.yml)

[![Built with Agent-Me](../assets/built-with-agent-me.svg)](../ecosystem/submit.md#built-with-agent-me-badge) [加入生态 →](../ecosystem/submit.md#中文投稿指南)

## 架构与边界

- **本地工作区**：Python、FastAPI、SQLite、React、TypeScript。不需要额外部署向量数据库或图数据库。分身页不调用外部模型，也不把查询存成聊天。
- **公开问答**：默认使用示例知识和本地检索，支持规划、检索、审查、写作和引用验证。[运行公共演示](../../README.md#quick-start)。
- **隐私与控制**：普通私有聊天会保存历史。另行启用外部推理时，部分路径可按授权发送上下文。删除记忆不等于删除独立导出和聊天副本。参见[数据边界](../TRUST.md)、[外发控制](../DISCLOSURE.md)与[主人控制](../OWNER_CONTROL.md)。
- **项目定位**：这是可运行的开源实验系统，不是自主执行授权，也不把虚构样例当成行业领先成绩。[评估方法](../V3_EVALUATION.md)。

## 深入了解

[分身算法与 API](../TWIN_ATLAS.md) · [系统架构](../ARCHITECTURE.md) · [交互式架构图](https://jzjzzzzzzz.github.io/agent-me/) · [从零重建 Agent-Me](../../LEARN.zh-CN.md) · [贡献指南](../../CONTRIBUTING.md) · [安全反馈](../../SECURITY.md)

本轮设计参考了 Second Me、Letta、Mem0 和 Graphiti。[对应实现和设计取舍](../TWIN_ATLAS.md#design-references)均可查阅。Agent-Me 自身采用 [MIT 许可证](../../LICENSE)。

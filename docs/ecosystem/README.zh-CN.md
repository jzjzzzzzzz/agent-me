# Agent-Me 开发者生态

[English](README.md) · [简体中文](README.zh-CN.md) · [运行示例](../examples/README.md#本地智能体接入) · [提交项目](submit.md#中文投稿指南)

Agent-Me 是个人 AI 分身。你的应用可以向它查询经过审核的经历或过去的选择规律，并向本人展示依据。哪些记录值得保留、下一步做什么，仍由本人决定。

## 接入与使用场景

以下示例由 **Agent-Me 项目维护**，本地运行，不是托管服务或已发布的 SDK。

| 想做什么 | 从这里开始 | 可以核对什么 |
| --- | --- | --- |
| 授权智能体查询 | [MCP 服务](../MCP.zh-CN.md) · [Codex 验证](../../scripts/check_mcp_codex.py) | 通过 stdio 读取依据或历史选择次数，不传主人密钥。 |
| 项目笔记助手 | [Python 工具](../examples/recall.py) · [运行步骤](../examples/README.md#本地智能体接入) | 只向另一个本地智能体提供匹配的经历和版本引用。 |
| 评审安排助手 | [Node.js 客户端](../examples/decision.mjs) · [决策模型](../../backend/app/twin_patterns.py) | 回答团队所在地的追问，再对照[日记](../examples/atlas.zh.md)核对同类选择的次数。 |
| 日记导入器 | [Markdown 格式](../TWIN_ATLAS.md#use-your-own-journal) · [解析器](../../backend/app/twin_journal.py) | 将带日期的记录通过 CLI 导入，先审核，再作为记忆使用。 |

[API 与命令行](../TWIN_ATLAS.md#local-api-and-cli) · [隐私边界](../TRUST.md) · [评测方法](../V3_EVALUATION.md) · [设计参考](../TWIN_ATLAS.md#design-references)

## 基于 Agent-Me 构建

**社区项目 · 核查日期 2027-01-02**。以下两个仓库都由 **PermutationResearch 同一团队**维护，均非官方发行版。运行结果来自该团队的公开记录，不是我们独立复现的结果。

### Company OS — Agent-Me Memory Bridge

[HSM-II 仓库](https://github.com/PermutationResearch/HSM-II) · PermutationResearch · 第三方集成 · **有本地运行记录**

Company OS 将[可检索的工作历史](https://github.com/PermutationResearch/HSM-II/blob/1c1aa17099f1a5ef255af4bb08dc2f3f31f02569/docs/company-os/AGENT_ME_WORK_ARCHIVE.md)与已确认记忆分开。[记忆桥接器](https://github.com/PermutationResearch/HSM-II/blob/1c1aa17099f1a5ef255af4bb08dc2f3f31f02569/docs/company-os/AGENT_ME_MEMORY_BRIDGE.md)提取可归因于本人的陈述，预览后才把选中的候选发往本机[记忆条目接口](../../backend/app/personal.py)，另行保存回执。[适配器](https://github.com/PermutationResearch/HSM-II/blob/1c1aa17099f1a5ef255af4bb08dc2f3f31f02569/scripts/agent_me_memory_bridge.py#L883)要求新增条目处于**待审核**状态，不会替主人确认。[桥接测试](https://github.com/PermutationResearch/HSM-II/blob/1c1aa17099f1a5ef255af4bb08dc2f3f31f02569/tests/test_agent_me_memory_bridge.py#L335)

- **实际运行**：[已合并的 PR #108](https://github.com/PermutationResearch/HSM-II/pull/108) 记录了修正说话人归属后，对 **4,011 个 Claude Code 会话**进行的本地测试。桥接器提出 **9 条候选，其中 8 条已经存在**。会话数不等于用户数、成功导入数或准确率；私有语料未公开。
- **重要经验**：标为用户角色的消息里可能有运行框架注入的指令或被引用的助手回复。[PR #114](https://github.com/PermutationResearch/HSM-II/pull/114) 还讨论了如何剔除自动回放。即使已脱敏，仍需核对是谁说的。
- **企业工作流 · 试点设计**：[PR #165](https://github.com/PermutationResearch/HSM-II/pull/165) 修改了三份文档。[Gestion Velora 方案](https://github.com/PermutationResearch/HSM-II/blob/1c1aa17099f1a5ef255af4bb08dc2f3f31f02569/docs/company-os/GESTION_VELORA_LIGHTHOUSE.md)提出将会议纪要中的人工纠错脱敏后转成评测样例，在留出数据上比较并由人审批。这些材料不能证明已生产部署、已签客户合同或已完成系统对接。

### Agent-Me 轨迹工具

[PermutationResearch/agent-me](https://github.com/PermutationResearch/agent-me) · PermutationResearch · 独立衍生仓库 · **实验工具与商业化原型**

这个独立发布的同名仓库[合入了上游历史](https://github.com/PermutationResearch/agent-me/commit/ec9804b3aa32e11cb9f9ec87796e3b2bcea8b127)，其中包含[这次 Agent-Me 提交](https://github.com/jzjzzzzzzz/agent-me/commit/309ba54d36945785ad47ea90e3c2ce5d5491b22f)。它围绕私有工作区扩展了智能体轨迹审核及改进流程。下列能力属于衍生项目，与本仓库的[只读记忆 MCP](../MCP.zh-CN.md) 不同。

| 方向 | 证据与边界 |
| --- | --- |
| 智能体轨迹 | [Trace studio](https://github.com/PermutationResearch/agent-me/blob/290b2d6b7fe8d747c3634cfa4cf637a997f4f1c1/docs/TRACES.md) 供用户审核已脱敏的 Claude Code、Codex 等历史记录。[导出器](https://github.com/PermutationResearch/agent-me/blob/290b2d6b7fe8d747c3634cfa4cf637a997f4f1c1/frontend/src/tracePack.ts#L54)只打包选中记录，导出不等于上传。 |
| GEPA | [优化器](https://github.com/PermutationResearch/agent-me/blob/290b2d6b7fe8d747c3634cfa4cf637a997f4f1c1/backend/app/optimization_engine.py#L96)为提示词或技能生成候选修改，供对比和[人工审核](https://github.com/PermutationResearch/agent-me/blob/290b2d6b7fe8d747c3634cfa4cf637a997f4f1c1/docs/OPTIMIZATION.md)。不能据此认定普遍提效。 |
| MCP | [本地 stdio 服务](https://github.com/PermutationResearch/agent-me/blob/290b2d6b7fe8d747c3634cfa4cf637a997f4f1c1/mcp/src/server.ts#L29)提供轨迹审核、导出和优化工具。见其[源码安装说明](https://github.com/PermutationResearch/agent-me/blob/290b2d6b7fe8d747c3634cfa4cf637a997f4f1c1/docs/MCP.md)。 |
| 商业化探索 | [提交与买方审核流程](https://github.com/PermutationResearch/agent-me/blob/290b2d6b7fe8d747c3634cfa4cf637a997f4f1c1/docs/SUBMISSIONS.md)包含报价。[部署说明](https://github.com/PermutationResearch/agent-me/blob/290b2d6b7fe8d747c3634cfa4cf637a997f4f1c1/docs/PUBLIC_LAUNCH.md)注明仅限本机。接受报价不等于正式授权、付款或取得收入。 |

## 社区文档

| 项目与维护者 | 如何使用 Agent-Me | 状态与证据 |
| --- | --- | --- |
| [agent-me](https://github.com/Pesach85/agent-me) · Pesach85 | 为 Claude Code 编写分支架构交接说明。 | 仅文档 · [初稿](https://github.com/Pesach85/agent-me/pull/1)及[后续修订](https://github.com/Pesach85/agent-me/pull/2)已在该分支合并。 |
| [agent-me](https://github.com/DINHCHUNG93/agent-me) · DINHCHUNG93 | 用越南语介绍个人分身及其证据机制。 | 局部介绍 · [README 改动](https://github.com/DINHCHUNG93/agent-me/commit/88b59b8f028a52fd517a604fb6b126341856f8d0)，非本仓库维护的语言版本。 |

## 研究与资源

下列记录讨论或收录 Agent-Me，不算应用接入、学术背书或部署数量。链接直达相应记录。

| 资源与维护者 | 引用方式 | 类别与状态 |
| --- | --- | --- |
| [选型 FAQ](https://github.com/turbo998/ai-research-public/blob/cf0889fd8539c7cbc25a696ffb39a552541e3f5a/workshops/github-trending-radar/docs/uniemployee-agent-me-bullflow-casecite-selection-faq.md) · turbo998 | 对比可审查的个人决策与其他智能体工作流。 | 中文技术文章 |
| [Voice-Brief](https://github.com/ParthBiyani/Voice-Brief/blob/dbfb4dde2dbb7456a7627d252fa56f913d4d20aa/eval/datasets/corpus.jsonl#L343) · ParthBiyani | 把本仓库地址和简介作为其[评测语料](https://github.com/ParthBiyani/Voice-Brief/blob/dbfb4dde2dbb7456a7627d252fa56f913d4d20aa/README.md)中的一条记录。 | 数据集提及，并非对分身能力的评测 |
| [XERJ Hub](https://hub.xerj.org/corpus/jzjzzzzzzz--agent-me) · XERJ | 标明仓库快照版本，提供本地索引步骤。 | 可检索的代码语料 |
| [Awesome Agentic Atlas](https://github.com/crazy54/awesome-agentic-atlas/blob/abb3fcac0e3a22e83893c7d4fbd217ac3abc7f7c/docs/repo/jzjzzzzzzz/agent-me/index.html) · crazy54 | 在智能体项目索引中收录本仓库。 | 目录条目 |
| [AI Tool Radar](https://github.com/NoPlanToLand44/ai-tool-radar/blob/3f1527f69d0ac76733769238c4da9c3958935037/digests/2026-10-25.md#L17-L18) · NoPlanToLand44 | 在 2026-10-25 的摘要中链接到本仓库。 | 资讯提及 |

## 加入生态

[提交项目](https://github.com/jzjzzzzzzz/agent-me/issues/new?template=ecosystem.yml) · [审核与 PR 流程](submit.md#中文投稿指南) · [使用徽章](submit.md#built-with-agent-me-badge)

第三方自行负责代码、许可、安全和数据处理。收录不代表背书、兼容性认证、技术支持或合作关系。接入个人档案前请检查版本和权限。更正或下架可使用同一表单；安全问题请走[私密反馈渠道](../../SECURITY.md)。

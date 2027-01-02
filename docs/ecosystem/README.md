# Agent-Me Ecosystem

[English](README.md) · [简体中文](README.zh-CN.md) · [Run an example](../examples/README.md) · [Submit a project](submit.md)

Agent-Me is a personal AI twin. Your application can ask it for a reviewed memory or a pattern in past decisions, then show the person what the answer rests on. The person still decides what to keep and what to do.

## Integrations and use cases

**Maintained here** by the Agent-Me project. These are local reference examples, not hosted services or published SDKs.

| Build | Start with | What you can verify |
| --- | --- | --- |
| Scoped agent tools | [MCP server](../MCP.md) · [Codex probe](../../scripts/check_mcp_codex.py) | Read evidence or choice counts over stdio without owner credentials. |
| Project notebook | [Python tool](../examples/recall.py) · [Run it](../examples/README.md#local-agent-integration) | Pass only matching events with revision references to another local agent. |
| Review planner | [Node.js client](../examples/decision.mjs) · [Decision model](../../backend/app/twin_patterns.py) | Answer a follow-up about the team and compare the resulting counts with the [journal](../examples/atlas.en.md). |
| Journal importer | [Markdown format](../TWIN_ATLAS.md#use-your-own-journal) · [Parser](../../backend/app/twin_journal.py) | Import dated observations with the CLI and review them before they become memories. |

[API and CLI](../TWIN_ATLAS.md#local-api-and-cli) · [Privacy boundaries](../TRUST.md) · [Evaluation](../V3_EVALUATION.md) · [Design references](../TWIN_ATLAS.md#design-references)

## Built with Agent-Me

**Community projects · reviewed 2027-01-02.** The next two repositories are maintained by **one team, PermutationResearch**. A reported run is that maintainer's account, not an independent reproduction. Neither repository is an official distribution.

### Company OS — Agent-Me Memory Bridge

[HSM-II repository](https://github.com/PermutationResearch/HSM-II) · PermutationResearch · External integration · **Reported local run**

Company OS keeps [searchable work history](https://github.com/PermutationResearch/HSM-II/blob/1c1aa17099f1a5ef255af4bb08dc2f3f31f02569/docs/company-os/AGENT_ME_WORK_ARCHIVE.md) separate from confirmed memory. Its [bridge](https://github.com/PermutationResearch/HSM-II/blob/1c1aa17099f1a5ef255af4bb08dc2f3f31f02569/docs/company-os/AGENT_ME_MEMORY_BRIDGE.md) looks for claims attributable to the owner, previews a selection and submits selected candidates to the loopback [entries API](../../backend/app/personal.py). It keeps receipts separately. The [adapter](https://github.com/PermutationResearch/HSM-II/blob/1c1aa17099f1a5ef255af4bb08dc2f3f31f02569/scripts/agent_me_memory_bridge.py#L883) expects **pending** entries, not automatically confirmed memories. [Bridge tests](https://github.com/PermutationResearch/HSM-II/blob/1c1aa17099f1a5ef255af4bb08dc2f3f31f02569/tests/test_agent_me_memory_bridge.py#L335)

- **What ran:** in [merged PR #108](https://github.com/PermutationResearch/HSM-II/pull/108), the team reports a local pass over **4,011 Claude Code sessions** after correcting speaker attribution. The bridge proposed **9 candidates**, **8 already present**. These are sessions, not users, successful imports or an accuracy score. The private corpus is not public.
- **What the team learned:** a user-role message can contain harness instructions or quoted assistant text. [PR #114](https://github.com/PermutationResearch/HSM-II/pull/114) documents another exclusion for automated replays. Reviewing provenance matters even after redaction.
- **Enterprise use case · pilot design:** [PR #165](https://github.com/PermutationResearch/HSM-II/pull/165) changed three documents. The [Gestion Velora plan](https://github.com/PermutationResearch/HSM-II/blob/1c1aa17099f1a5ef255af4bb08dc2f3f31f02569/docs/company-os/GESTION_VELORA_LIGHTHOUSE.md) describes turning a correction to board minutes into a redacted evaluation case, testing on held-out examples and requiring human approval. This is not evidence of production deployment, a customer contract or a completed handoff.

### Agent-Me trace tooling

[PermutationResearch/agent-me](https://github.com/PermutationResearch/agent-me) · PermutationResearch · Independent derivative · **Experimental tooling and commercial prototype**

This separately published repository [merged upstream history](https://github.com/PermutationResearch/agent-me/commit/ec9804b3aa32e11cb9f9ec87796e3b2bcea8b127), including [this Agent-Me commit](https://github.com/jzjzzzzzzz/agent-me/commit/309ba54d36945785ad47ea90e3c2ce5d5491b22f). It extends the private workspace with a trace review and improvement workflow. These features belong to the derivative. Its trace server is separate from our [read-only memory MCP](../MCP.md).

| Area | Evidence and limits |
| --- | --- |
| Agent traces | [Trace studio](https://github.com/PermutationResearch/agent-me/blob/290b2d6b7fe8d747c3634cfa4cf637a997f4f1c1/docs/TRACES.md) reviews redacted Claude Code, Codex and other histories. The [exporter](https://github.com/PermutationResearch/agent-me/blob/290b2d6b7fe8d747c3634cfa4cf637a997f4f1c1/frontend/src/tracePack.ts#L54) packages selected records, not an automatic upload. |
| GEPA | The [optimizer](https://github.com/PermutationResearch/agent-me/blob/290b2d6b7fe8d747c3634cfa4cf637a997f4f1c1/backend/app/optimization_engine.py#L96) proposes prompt or skill changes for comparison and [human review](https://github.com/PermutationResearch/agent-me/blob/290b2d6b7fe8d747c3634cfa4cf637a997f4f1c1/docs/OPTIMIZATION.md). No general performance gain is established. |
| MCP | A [local stdio server](https://github.com/PermutationResearch/agent-me/blob/290b2d6b7fe8d747c3634cfa4cf637a997f4f1c1/mcp/src/server.ts#L29) offers trace review, export and optimization tools. See its [source installation guide](https://github.com/PermutationResearch/agent-me/blob/290b2d6b7fe8d747c3634cfa4cf637a997f4f1c1/docs/MCP.md). |
| Commercial exploration | [Intake and buyer review](https://github.com/PermutationResearch/agent-me/blob/290b2d6b7fe8d747c3634cfa4cf637a997f4f1c1/docs/SUBMISSIONS.md) include priced proposals. The [deployment note](https://github.com/PermutationResearch/agent-me/blob/290b2d6b7fe8d747c3634cfa4cf637a997f4f1c1/docs/PUBLIC_LAUNCH.md) specifies localhost only. An accepted proposal is not a signed license, payment or revenue. |

## Community documentation

| Project and maintainer | Contribution | Status and evidence |
| --- | --- | --- |
| [agent-me](https://github.com/Pesach85/agent-me) · Pesach85 | Documents the architecture of a fork for Claude Code handoff. | Documentation only · [initial guide](https://github.com/Pesach85/agent-me/pull/1) and [corrections](https://github.com/Pesach85/agent-me/pull/2) merged in the fork. |
| [agent-me](https://github.com/DINHCHUNG93/agent-me) · DINHCHUNG93 | Introduces the AI twin and its evidence model to Vietnamese readers. | Partial introduction · [README change](https://github.com/DINHCHUNG93/agent-me/commit/88b59b8f028a52fd517a604fb6b126341856f8d0), not a maintained locale here. |

## Research and resources

These are references **about** Agent-Me, not application integrations, academic endorsements or deployment counts. Each link goes to the relevant record.

| Resource and maintainer | How it references Agent-Me | Category / status |
| --- | --- | --- |
| [Selection FAQ](https://github.com/turbo998/ai-research-public/blob/cf0889fd8539c7cbc25a696ffb39a552541e3f5a/workshops/github-trending-radar/docs/uniemployee-agent-me-bullflow-casecite-selection-faq.md) · turbo998 | Compares inspectable personal decisions with other agent workflows. | Technical article in Chinese |
| [Voice-Brief](https://github.com/ParthBiyani/Voice-Brief/blob/dbfb4dde2dbb7456a7627d252fa56f913d4d20aa/eval/datasets/corpus.jsonl#L343) · ParthBiyani | Includes the repository URL and summary as one item in its [evaluation corpus](https://github.com/ParthBiyani/Voice-Brief/blob/dbfb4dde2dbb7456a7627d252fa56f913d4d20aa/README.md). | Dataset mention, not an evaluation of the twin |
| [XERJ Hub](https://hub.xerj.org/corpus/jzjzzzzzzz--agent-me) · XERJ | Provides a pinned repository snapshot and local indexing instructions. | Searchable code corpus |
| [Awesome Agentic Atlas](https://github.com/crazy54/awesome-agentic-atlas/blob/abb3fcac0e3a22e83893c7d4fbd217ac3abc7f7c/docs/repo/jzjzzzzzzz/agent-me/index.html) · crazy54 | Catalogues the repository in an agent project index. | Directory record |
| [AI Tool Radar](https://github.com/NoPlanToLand44/ai-tool-radar/blob/3f1527f69d0ac76733769238c4da9c3958935037/digests/2026-10-25.md#L17-L18) · NoPlanToLand44 | Links to the repository in its October 25, 2026 digest. | Newsletter mention |

## Join the ecosystem

[Submit a project](https://github.com/jzjzzzzzzz/agent-me/issues/new?template=ecosystem.yml) · [Review criteria and PR instructions](submit.md) · [Use the badge](submit.md#built-with-agent-me-badge)

Third parties maintain their own code, licenses, security and data practices. Listing is not endorsement, compatibility certification, support or a partnership. Check the linked version and permissions before connecting a real archive. Use the same form for corrections or removal; report vulnerabilities [privately](../../SECURITY.md).

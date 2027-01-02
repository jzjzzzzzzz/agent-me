<div align="center">

# Agent-Me

### A personal AI twin that learns from your decisions.

Connect your notes, experiences and choices. See what your twin remembers, why it asks a question, and how its view of you changes over time.

**Local-first · Open source · No API key required**

<p>
  <a href="https://github.com/jzjzzzzzzz/agent-me/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/jzjzzzzzzz/agent-me/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://github.com/jzjzzzzzzz/agent-me/releases"><img alt="Release" src="https://img.shields.io/github/v/release/jzjzzzzzzz/agent-me"></a>
  <img alt="Python" src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&amp;logoColor=white">
  <img alt="Node.js" src="https://img.shields.io/badge/Node.js-22%2B-339933?logo=nodedotjs&amp;logoColor=white">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-4c1"></a>
</p>

[Quick start](#quick-start) · [How it learns](#how-it-learns) · [MCP](docs/MCP.md) · [Ecosystem](#agent-me-ecosystem) · [Private setup](docs/PERSONAL.md) · [API](docs/TWIN_ATLAS.md#local-api-and-cli) · [Roadmap](ROADMAP.md)

[English](README.md) · [简体中文](docs/i18n/README.zh-CN.md) · [All languages](docs/LOCALIZATION.md)

</div>

## What would I choose this time?

Rowan, a fictional designer, has recorded six design reviews. Three happened in the studio and three by video. Counting votes won't tell you where the next review should happen.

**Agent-Me asks one question: Is the team local or remote?**

| What Rowan remembers | What the twin found | Evidence worth keeping |
| --- | --- | --- |
| Local team | Studio, 3 out of 4 times | Once, snow closed the roads. Rowan used video. |
| Remote team | Video, 2 out of 2 times | Screen sharing was enough to check the dimensions. |

Tell it **“Design review, if team is remote?”** and it can skip the question. Change the answer, inspect the exception, or record what you actually chose. The estimate never becomes a fact about you.

[Read Rowan’s notebook](docs/examples/atlas.en.md) · [Chinese example](docs/examples/atlas.zh.md) · [Decision algorithm](backend/app/twin_patterns.py)

## Quick start

Python 3.11+ and [uv](https://docs.astral.sh/uv/) 0.11 or 0.12. No web client or model key required.

```bash
git clone https://github.com/jzjzzzzzzz/agent-me.git
cd agent-me
UV_PROJECT_ENVIRONMENT="$PWD/.venv" uv sync --project backend --locked --extra mcp
.venv/bin/python scripts/twin_demo.py
```

The CLI loads 12 fictional records into a temporary workspace and prints the decision breakdown. Add `--lang zh` for Chinese or `--api` for a disposable loopback API. On Windows use `.venv\Scripts\python.exe`. For tests use `make setup`.

### Connect another agent with MCP

Run the [official read-only stdio server](docs/MCP.md) from Codex or another MCP client. For a local integration check with Codex CLI installed:

```bash
.venv/bin/python scripts/check_mcp_codex.py
```

- `memory_search` returns matching reviewed records with revision references.
- `decision_pattern` returns counts and a versioned follow-up, never approval to act.

The test uses temporary Codex configuration and fictional data. Real workspaces require a separate expiring grant. Only grant what your host may see; it can forward tool results to its model. [Configure permissions](docs/MCP.md#authorize-a-real-workspace) · [中文接入指南](docs/MCP.zh-CN.md)

### Build your own AI Twin

1. [Initialize private storage](docs/PERSONAL.md) outside public `knowledge/`.
2. Use the owner CLI to register and approve a source, then [ingest a dated journal](docs/TWIN_ATLAS.md#use-your-own-journal).
3. Review each candidate's evidence and confirm it explicitly. The [CLI and API](docs/TWIN_ATLAS.md#local-api-and-cli) support private reads; the MCP client gets only its granted subset.

For the public knowledge API only, copy `.env.example` to `.env` and run `docker compose up --build`. Check [readiness](http://localhost:8000/ready). Personal mode is off by default.

## How it learns

| Layer | What it does | Implementation |
| --- | --- | --- |
| Experience | Preserves an exact excerpt, source revision, occurrence and validity window. | [Journal](backend/app/twin_journal.py) · [Ingestion](backend/app/learning.py) |
| Core memory | Organizes confirmed identity, goals, projects and preferences. Conflicting aliases stay visible for review. | [Atlas](backend/app/twin_atlas.py) |
| Recall | Ranks records with local lexical and subword signals. Shared tags connect related experiences without claiming a direct match. | [Hybrid retrieval](backend/app/hybrid.py) |
| Time | Separates “when was this true?” from “when did the twin learn it?” Compare reviews without changing the effective date. | [Identity & time](docs/IDENTITY_TIME.md) |
| Decisions | Compares like-for-like choices. It asks about a condition only when stable groups predict different choices and improve on a constant answer. | [Decision model](backend/app/twin_patterns.py) |
| Feedback | Stores your actual choice and reason as a candidate. Replays past decisions against a habit baseline to check whether questions helped. | [Walkthrough](docs/TWIN_ATLAS.md) |

**Learning here means revising memory and recomputing patterns.** You can preview supervised examples for a single decision topic, but Agent-Me does not silently retrain a language model, clone your voice, or act on a predicted choice. These are experimental capabilities, not a claim of human-level judgment or a new release.

## Use it from another local agent

For trusted owner applications, the private HTTP API is separate from scoped MCP access. After [private setup](docs/PERSONAL.md), use the token of your own local instance:

```bash
curl -sS http://127.0.0.1:8000/api/v1/personal/twin \
  -H "Authorization: Bearer $PERSONAL_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"question":"Design review","budget":1400}'
```

The response separates `core`, `archive`, `related` and `patterns`. `brief` is a character-bounded JSONL context packet with revision references. A follow-up revalidates its evidence before narrowing the answer. [API, CLI and alignment examples →](docs/TWIN_ATLAS.md#local-api-and-cli)

## Agent-Me Ecosystem

Use the twin as a local memory layer for your app. Ask for evidence behind a choice, show the source, and leave the decision to the person.

**Integrations & use cases** · [MCP server](docs/MCP.md) · [Run the cookbook](docs/examples/README.md) · [Python: recall a project](docs/examples/recall.py) · [JavaScript: follow a decision](docs/examples/decision.mjs)

### Built with Agent-Me

One independent team, **PermutationResearch**, maintains both projects below.

| Project | How it uses Agent-Me | Evidence |
| --- | --- | --- |
| [Company OS · Memory Bridge](https://github.com/PermutationResearch/HSM-II/blob/1c1aa17099f1a5ef255af4bb08dc2f3f31f02569/docs/company-os/AGENT_ME_MEMORY_BRIDGE.md) | Turns conversation history into candidate memories for owner review. | [Reported run](https://github.com/PermutationResearch/HSM-II/pull/108) · 4,011 Claude Code sessions, 9 candidates, 8 already present. |
| [Agent-Me trace tooling](docs/ecosystem/README.md#agent-me-trace-tooling) | Adds selective trace export, GEPA experiments and local MCP tools. | Independent derivative · commercial prototype, not the upstream read-only MCP server. |

[Community projects](docs/ecosystem/README.md) · [Research & resources](docs/ecosystem/README.md#research-and-resources) · [Submit a project](https://github.com/jzjzzzzzzz/agent-me/issues/new?template=ecosystem.yml)

[![Built with Agent-Me](docs/assets/built-with-agent-me.svg)](docs/ecosystem/submit.md#built-with-agent-me-badge) [Join the ecosystem →](docs/ecosystem/submit.md)

## Architecture

```mermaid
flowchart LR
  Journal[Notes and decisions] --> Review[Owner review]
  Review --> Store[(Versioned SQLite memory)]
  Store --> Profile[Core profile]
  Store --> Episodes[Experience archive]
  Store --> Choices[Conditional choices]
  Profile --> Twin[My twin]
  Episodes --> Twin
  Choices --> Twin
  Twin -->|Actual choice, not prediction| Review
```

One Python core serves the owner CLI, FastAPI and local MCP tools. There is no separate graph or vector service to operate. The [public knowledge pipeline](docs/ARCHITECTURE.md) also supports role-based planning, retrieval, critique, writing and optional citation checks. Checking a citation path does not establish that a statement is true.

## Privacy and control

- **Public and private are separate.** Never put personal data in `knowledge/`. Your private workspace requires explicit setup and a token. Local storage is not an encrypted vault.
- **Twin inference runs locally.** It uses confirmed, eligible non-sensitive records. It doesn't send this view to a provider or save its questions as conversations. Private chat is a separate, persistent feature.
- **External inference is optional.** An enabled provider can receive questions and selected context on permitted paths. Read [disclosure controls](docs/DISCLOSURE.md), [trust boundaries](docs/TRUST.md) and [deployment guidance](docs/DEPLOYMENT.md) before enabling it.
- **You can change your mind.** Review a revision, withdraw a source or delete memory. Separate exports and saved conversations have their own lifecycles. [Owner controls](docs/OWNER_CONTROL.md)

## Evaluation

```bash
make lint test docs
make evaluate
make evaluate-adaptive
.venv/bin/python -m pytest backend/tests/test_twin_atlas.py -q
```

The [tests](backend/tests/test_twin_atlas.py) check bilingual ingestion, interrupted reviews, historical cutoffs, conflicting evidence, project scope, deletion, stale follow-ups and decision replay. The example above demonstrates behavior on fictional choices. It is not a benchmark result. [Evaluation methods and limitations](docs/V3_EVALUATION.md)

## Explore the project

- [Architecture](docs/ARCHITECTURE.md) · [HTTP API](docs/API.md) · [Private intelligence](docs/V3_ARCHITECTURE.md)
- [Learn by rebuilding Agent-Me](LEARN.md) · [中文课程](LEARN.zh-CN.md) · [Roadmap](ROADMAP.md)
- [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [License: MIT](LICENSE)
- [Design references](docs/TWIN_ATLAS.md#design-references): Second Me, Letta, Mem0 and Graphiti informed this implementation. None is a runtime dependency.

<details>
<summary>Optional OpenAI-compatible provider</summary>

### Optional OrcaRouter provider

Agent-Me's provider path uses the OpenAI-compatible Chat Completions API, so it can connect to
[OrcaRouter](https://www.orcarouter.ai/ref/ref_a8d28bcd0c266af4ae1c) without a provider-specific
SDK. Create an OrcaRouter API key, then set the following values in your private `.env`:

```dotenv
LLM_BASE_URL=https://api.orcarouter.ai/v1
LLM_API_KEY=sk-orca-YOUR_KEY
LLM_MODEL=orcarouter/auto
```

Restart the API. Keep credentials in your private environment. See [configuration and trust](docs/TRUST.md).

</details>

## Acknowledgements

Special thanks to [BizBot](https://bizbot.zvo.cn/), developed by Weifang Leimingyun Network Technology Co., Ltd., for providing automated outreach and promotion support for Agent-Me.

[![Powered by OrcaRouter](https://img.shields.io/badge/Powered_by-OrcaRouter-2563eb)](https://www.orcarouter.ai/ref/ref_a8d28bcd0c266af4ae1c)

Agent-Me is an approved [OrcaRouter](https://www.orcarouter.ai/ref/ref_a8d28bcd0c266af4ae1c)
partner and supports its OpenAI-compatible gateway as an optional inference provider. The links
above are referral links; Agent-Me may receive 5% of referred workspace usage at no additional cost
to the user.

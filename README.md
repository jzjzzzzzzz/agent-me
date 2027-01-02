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

[Quick start](#quick-start) · [How it learns](#how-it-learns) · [Ecosystem](#agent-me-ecosystem) · [Private setup](docs/PERSONAL.md) · [API](docs/TWIN_ATLAS.md#local-api-and-cli) · [Roadmap](ROADMAP.md)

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

![Agent-Me's local workspace showing the two possible review contexts and the six recorded choices](docs/assets/atlas-en.png)

[Read Rowan’s notebook](docs/examples/atlas.en.md) · [Try the Chinese example](docs/examples/atlas.zh.md) · [Inspect the decision algorithm](backend/app/twin_patterns.py)

## Quick start

### Run the twin locally

Requires Git, Python 3.11+, [uv](https://docs.astral.sh/uv/) 0.11 or 0.12, and Node.js 22.12+ with npm for the web UI.

```bash
git clone https://github.com/jzjzzzzzzz/agent-me.git
cd agent-me
UV_PROJECT_ENVIRONMENT="$PWD/.venv" uv sync --project backend --locked --extra dev
.venv/bin/python scripts/twin_demo.py
```

For the interactive version, run from the same directory:

```bash
(cd frontend && npm ci && npm run build)
.venv/bin/python scripts/twin_demo.py --web
```

Open [127.0.0.1:8765](http://127.0.0.1:8765), enter the temporary token printed by the terminal, then choose **Unlock → My twin**. The demo loads 12 fictional records into a temporary workspace. Ctrl+C discards it. Add `--lang zh` for the Chinese notebook. On Windows use `.venv\Scripts\python.exe`.

### Build your own AI Twin

1. **Create a private workspace.** Follow [the setup guide](docs/PERSONAL.md). Keep real notes outside the repository. The default public demo reads only sample knowledge.
2. **Bring your history.** Add individual memories, capture a passage from private chat, or import a [dated Markdown journal](docs/TWIN_ATLAS.md#use-your-own-journal) in the review workbench.
3. **Review each candidate.** Check the source, subject and effective date. Decide what to keep, correct, replace or forget.
4. **Open My twin.** Ask about a profile field, look up a past project, or explore a recurring decision. Confirm new observations to update the next view.

<details>
<summary>Run just the public knowledge assistant with Docker Compose</summary>

```bash
cp .env.example .env
docker compose up --build
```

Open the [web app](http://localhost:5173), [API explorer](http://localhost:8000/docs) or [readiness check](http://localhost:8000/ready). Personal mode is off by default. The public assistant can retrieve passages and compare an ordinary answer with a verified workflow.

</details>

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

The private API serves both the web client and your own integrations. After [private setup](docs/PERSONAL.md), use the token of your own local instance:

```bash
curl -sS http://127.0.0.1:8000/api/v1/personal/twin \
  -H "Authorization: Bearer $PERSONAL_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"question":"Design review","budget":1400}'
```

The response separates `core`, `archive`, `related` and `patterns`. `brief` is a character-bounded JSONL context packet with revision references. A follow-up revalidates its evidence before narrowing the answer. [API, CLI and alignment examples →](docs/TWIN_ATLAS.md#local-api-and-cli)

## Agent-Me Ecosystem

Use the twin as a local memory layer for your app. Ask for evidence behind a choice, show the source, and leave the decision to the person.

**Integrations & use cases** · [Run the cookbook](docs/examples/README.md) · [Python: recall a project](docs/examples/recall.py) · [JavaScript: follow a decision](docs/examples/decision.mjs)

### Built with Agent-Me

One independent team, **PermutationResearch**, maintains both projects below.

| Project | How it uses Agent-Me | Evidence |
| --- | --- | --- |
| [Company OS · Memory Bridge](https://github.com/PermutationResearch/HSM-II/blob/1c1aa17099f1a5ef255af4bb08dc2f3f31f02569/docs/company-os/AGENT_ME_MEMORY_BRIDGE.md) | Turns conversation history into candidate memories for owner review. | [Reported run](https://github.com/PermutationResearch/HSM-II/pull/108) · 4,011 Claude Code sessions, 9 candidates, 8 already present. |
| [Agent-Me trace tooling](docs/ecosystem/README.md#agent-me-trace-tooling) | Adds selective trace export, GEPA experiments and local MCP tools. | Independent derivative · commercial prototype, not upstream features. |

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

The server is Python and FastAPI. The interface is React and TypeScript. There is no separate graph or vector service to operate. The [public knowledge pipeline](docs/ARCHITECTURE.md) also supports role-based planning, retrieval, critique, writing and optional citation checks. Checking a citation path does not establish that a statement is true.

## Privacy and control

- **Public and private are separate.** Never put personal data in `knowledge/`. Your private workspace requires explicit setup and a token. Local storage is not an encrypted vault.
- **My twin stays local.** It uses confirmed, eligible non-sensitive records. It doesn't send this view to a provider or save its questions as conversations. Private chat is a separate, persistent feature.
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

- [Architecture](docs/ARCHITECTURE.md) · [Interactive diagram](https://jzjzzzzzzz.github.io/agent-me/) · [HTTP API](docs/API.md) · [Private intelligence](docs/V3_ARCHITECTURE.md)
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

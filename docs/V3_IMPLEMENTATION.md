# Agent-Me v3 implementation ledger

> Historical audit before the agent-only migration. Client build and visual checks below are archived results, not current installation or verification steps.

Implementation branch: feat/agent-me-v3-adaptive-intelligence. Audit base: b570f78.
Integration review: [#258](https://github.com/jzjzzzzzzz/agent-me/pull/258).
- [x] P0: 359-file inventory, docs, API, schema, workflows, tests and repository state reviewed.
  No open issues; #254 release, #256 semver and #257 Vite open at audit. See V3_EVALUATION.
- [x] P1: show zero personal lookups for disabled/skip, independent filtering, explicit overrides,
  scope and two time axes; exercise both private chat and personal ask, benchmark A–O.
- [x] P2: evaluate hybrid ranking vs existing; prove deletion and project isolation; require
  review before use; exclude future and target choices and post-cutoff feedback.
- [x] P3: prove local-only opt-in, cooldown and dismissal, tools with explicit approval,
  real bilingual client requests and mobile/desktop browser checks.
- [x] P4: run unchanged gates plus new tests, reproducible artifacts and assess limitations.

P1 checkpoint: 7 new offline tests passed including API, preflight spy, project/situation
override, expiration, prior revision and deletion. A–M frozen fictional fixture, gate and
post-filter ablations runnable with scripts/evaluate_adaptive.py. Proactive cases N/O and
decision ranking are reserved for their actual runtimes. Dependency refresh passed npm audit,
typecheck and 382 existing frontend tests.

P2 checkpoint: six new tests passed for decisions/feedback, negative scope and poisoning,
learning controls, revocation and vector cache changes, authenticated private routes.
- [x] Local hybrid, decision comparison, signal proposals and preference timeline integrated.
- [x] Chronological comparison, reminders and product checks tracked below.

P3 checkpoint: five inbox/tool tests; 40 Playwright tests passed in desktop and mobile
Chrome projects, including record → review → compare, opt-in, dashboard and history trace.
N/O reminders and chronological rankings now run on fictional inputs. No predictive win
over simple frequency on this small split. Coverage is for these vertical slices only.

P4 engineering checkpoint:
- [x] The same held-out fixture reproduces with a fixed clock and seeded UUID tie breaks;
  running an isolated copy of b570f78 matched all 29 control outcomes (one disabled).
- [x] Added the comparison agent intent, approved project aliases, read-only agenda, verified
  import graph integrity and blocked revoked evidence before approved tool execution.
- [x] Scoped the private UI to a lazy chunk; added tests of Chinese explanations, locking,
  local reports, dismissals, corrections and review. CI runs the offline benchmark.
- [x] Added five authorized, offline schema adapters with fictional contract tests.

## Verification and release decision

At implementation commit 7b4ef96, local regression passed on Python 3.12.13 (1,325 in
35.07 s) and 3.11.15 (1,325 in 35.82 s). These totals include API authentication, historical
deletion, migration, rollback and portability tests. Clean npm ci and npm audit (0 reported),
Ruff lint/format, lock and version checks, TypeScript including E2E, ESLint, production build,
386 Vitest cases and 42 Playwright cases passed. Browser runs used installed Chrome with the
repository gateway and temporary fictional workspace, 21 cases per desktop/mobile viewport.
Existing make evaluate gates passed unchanged, verified collaboration 4/4, follow-ups 14/14,
knowledge and docs checks passed, and docker compose config validated without resolving
an owner env file. No provider ran. See [results](V3_EVALUATION.md) for denominators and
[architecture](V3_ARCHITECTURE.md) for opt-in behavior, migration and examples.

Recheck from a clean Git worktree:
```bash
make setup
make lint audit test docs knowledge-check evaluate
python3 scripts/check_private_data.py
.venv/bin/python scripts/evaluate_followup_retrieval.py
.venv/bin/python scripts/evaluate_collaboration.py --workflow verified
cd frontend && npm run build && npx playwright install chromium && npm run test:e2e
```
For locally installed Google Chrome, use `AGENT_ME_E2E_CHROME=1 make e2e` from the root instead.
Do not run browser tests against an owner server.

**Opt-in research preview; not a stable v3 release.** The audited baseline was 2.2.0.
The integrated tree uses the 2.3.0 package markers from #254, with the dependency fixes
from #256 and #257. This change does not publish a release or enable execution authority.

The [GitHub-hosted preview CI](https://github.com/jzjzzzzzzz/agent-me/actions/runs/51225862223)
also exercised the Compose build, readiness and smoke tests. The integrated 2.3.0 tree
passed the same local Python suites (1,325 each), 386 Vitest cases, 42 Playwright cases,
version consistency, audit, lint, build and the offline benchmark.

- **Implemented and locally verified:** scoped local recall, live claim checks, preference
  timeline, explicit signals and review, structured choices, opt-in inbox, typed local tool
  metadata and task prerequisites, agenda, bilingual view and synthetic benchmark.
- **Experimental:** learned gate, hashed subword vectors, ranking heuristics, invitation
  timing and confidence. A3 and J2 remain wrong. Rankers tie frequency; no claim of
  human simulation, generalization, learned semantics or continuous model training.
- **Implemented but not verified with external systems:** optional trusted scorer/encoder
  and reranker interfaces, and five offline row adapters. Only controlled inputs tested.
- **Not exercised locally:** the Docker daemon was unavailable; use the hosted container
  job above for that check. External data runs require authorization and version-specific
  scoring. No provider-dependent or device-farm run was initiated.
- **Next work:** evaluate unseen workspaces, independent turn-level usefulness ratings and
  calibration. Can bilingual matches pass utility without admitting off-topic choices?
  Does feedback help when alternatives differ? What interruption budget helps actual owners?
  Measure large-workspace scans, refine diversity/context packing, and test dense encoders
  against a lexical-only control without exporting private text.
- **Product backlog:** adaptive relationship/document evidence and richer interval reasoning;
  project controls in decision/timeline views (supported by API); transferable or separately
  erasable inbox settings; DST-aware reminders; broader project, research, document and
  milestone tools. Three transactional tools are registered, not a general plugin runtime.
  Establish a versioned downgrade plan for extended task JSON before a public release.

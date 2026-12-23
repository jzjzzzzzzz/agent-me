# Agent-Me v3 implementation ledger

Branch: feat/agent-me-v3-adaptive-intelligence. Base: b570f78. No release or main merge.
- [x] P0: 359-file inventory, docs, API, schema, workflows, tests and repository state reviewed.
  No open issues; #254 release, #256 semver and #257 Vite open at audit. See V3_EVALUATION.
- [x] P1: show zero personal lookups for disabled/skip, independent filtering, explicit overrides,
  scope and two time axes; exercise both private chat and personal ask, benchmark A–O.
- [x] P2: evaluate hybrid ranking vs existing; prove deletion and project isolation; require
  review before use; exclude future and target choices and post-cutoff feedback.
- [x] P3: prove local-only opt-in, cooldown and dismissal, tools with explicit approval,
  real bilingual client requests and mobile/desktop browser checks.
- [ ] P4: run unchanged gates plus new tests, reproducible artifacts and assess limitations.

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

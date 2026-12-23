# Agent-Me Adaptive Memory Benchmark

## Before editing (b570f78)

Python 3.12, uv 0.11.28, Node 24.18.0. Locked baseline: pytest 1296 passed (37.15 s),
Vitest 382 passed, tsc and Vite production build passed. npm audit failed (4 development
tree findings: parse5/jsdom, semver, Vite). All make evaluate gates plus verified collaboration
passed: collaboration 4/4 each, memory 18/18, learning 24/24, semantic fixture validation 12
(no model), identity 19/19, retrieval 20/20, accountability 28/28, public retrieval 20/26,
chat 24/24, private matching 23/28 each, personal questions 65/65 direct, 0/42 unsupported
answered, 11/11 reworded; agency 17/17, owner 14/14, longitudinal 20 stages.

New acceptance: no unauthorized evidence, no use of expired or deleted records; report
gate precision/recall, ranking and answer utility independently. Do not use test labels for tuning.

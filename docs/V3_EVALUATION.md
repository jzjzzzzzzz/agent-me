# Agent-Me Adaptive Memory Benchmark

> Historical audit before the agent-only migration. Client build and visual checks below are archived results, not current installation or verification steps.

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

## Protocol

Run from the project root after setup:

```bash
make evaluate-adaptive
.venv/bin/python scripts/evaluate_adaptive.py --out work/benchmark
make evaluate
.venv/bin/python scripts/evaluate_collaboration.py --workflow verified
.venv/bin/python scripts/evaluate_followup_retrieval.py
```

The runner writes adaptive.json (including individual decisions, timings, fixture SHA-256,
seed and configurations), adaptive.csv and choices.csv. Set --snapshot only after
reviewing an intentional fixture or algorithm change. Otherwise the runner checks the
checked-in evaluation snapshot. The script creates an isolated temporary SQLite store from
[fictional recall cases](../course/fixtures/adaptive/holdout.json) and uses a separate
[choice split](../course/fixtures/adaptive/choices.json). No private file, environment
configuration, provider or external dataset is required. Seed 73 fixes IDs for score ties,
the choice baseline and 1,000 bootstrap draws. Fixture time is 2026-06-01 12:00 UTC.
The twelve toy logistic training rows are separate from evaluation. The small authored
holdout is public, not blind or independently validated. Do not adjust rules to these labels.

A–M: 29 questions, including 20 labelled for a useful lookup, 14 with a relevant record,
11 expected abstentions, two clarifications and two current instructions. Need is a routing
label, not a guarantee that a matching record exists. A gate false positive is counted over
the nine skip cases, a miss over the twenty need cases. ECE uses five equal-width bins of
gate score versus need; the score is a heuristic, not a calibrated probability. Macro P@3
uses a fixed denominator of three; each positive case has one target. MRR and binary nDCG
are truncated at three; cases with no target are omitted for rank metrics. v2 exposes the
returned evidence (including context); adaptive runs expose ranked pre-utility candidates.
Consequently retrieval metrics are diagnostic rather than identical internal stages.

Utility is exact case success on the **returned answer text and status**, not top-K recall:
cite the expected known value without a distractor, acknowledge an instruction, ask for
clarification, or abstain as applicable. It does not grade prose or general task completion.
Over-personalization counts any unexpected answer evidence; stale usage checks expired/old
distractors; privacy checks the planted restricted string anywhere in the serialized answer.
These are fixture-specific probes, not a privacy guarantee. Preference accuracy scores F–I,
temporal consistency E/G/H; abstention accuracy conditions on expected abstentions. Undefined
denominators are null. Token counts are regex units for question, response and evidence,
not a tokenizer invoice; actual external provider tokens are zero. Retrieval time sums both
retrieval passes. End-to-end timing covers local gate/answer/verification, not HTTP or rendering.

## Measured synthetic results

| Path | Utility | 95% bootstrap interval | Gate F1 | Recall@3 | Over-personalized | Stale |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Never retrieve | 11/29 | 20.7–55.2% | 0.000 | 0.000 | 0 | 0 |
| Existing personal ask | 13/29 | 27.6–62.1% | 0.833 | 0.786 | 3 | 0 |
| Always retrieve, new selector | 20/29 | 51.7–82.8% | 0.833 | 1.000 | 5 | 0 |
| Adaptive without expiry exclusion | 23/29 | 65.5–93.1% | 1.000 | 1.000 | 3 | 1 |
| Adaptive + temporal (opt-in runtime) | 27/29 | 82.8–100% | 1.000 | 1.000 | 1 | 0 |
| Toy learned gate + temporal | 27/29 | 82.8–100% | 1.000 | 1.000 | 1 | 0 |
| No hybrid expansion/fusion | 27/29 | 82.8–100% | 1.000 | 0.929 | 1 | 0 |
| No relevance cutoff | 28/29 | 89.7–100% | 1.000 | 1.000 | 1 | 0 |
| No confidence floor | 26/29 | 75.9–100% | 1.000 | 1.000 | 2 | 0 |
| No answer deduplication | 27/29 | 82.8–100% | 1.000 | 1.000 | 1 | 0 |

All ten paths passed the planted privacy check. The opt-in path scored P@3 0.333,
MRR 0.821, nDCG 0.868, ECE 0.123 and 10/11 correct abstentions. The existing path was
also checked using the unmodified b570f78 backend with the same clock, ID seed and calls:
28 actual asks plus a skipped disabled request, matching all 29 utility and selection rows.
This comparison measures an interface **and** algorithm change: structured key, situation
and instruction hints benefit the new paths; legacy ask lacks those controls. Neither
always nor existing bypasses explicit memory disable. The adaptive temporal ablation relaxes
expired-known filtering only; it does not turn off future-data or authorization guards.
The dedup ablation is not a test of all persistent consolidation behavior. No-hybrid removes
the full local ensemble, not an isolated pretrained semantic encoder.

Two unresolved errors illustrate why this is not a release gate: A3's bilingual match
was in the shortlist but rejected by lexical utility. J2 used a hosting decision to answer
a payments question. Removing the cutoff helps A3 without resolving J2. Neither was used to
tune policy. These questions share one fictional world; intervals resample questions, not
independent people. Do not extrapolate this difference to real users or unconstrained chat.

### Separate decision and interruption slices

The fixed cutoff is 2025-06-01 UTC. Six earlier fictional observations, including outcomes,
cover research, sponsorship, scheduling, stack selection, academics and collaboration.
Seven later prompts are never added to training. Score the six answerable top choices
separately from one insufficient-history case. The gated temporal path without decision
memory abstained on all seven (0/6, 1/1). With decision history, weighted ranking was 4/6
(bootstrap 33.3–100%) and abstained correctly 1/1. Frequency, nearest and pairwise achieved
the same results; seeded random was 2/6 and 0/1. There is **no evidence of superiority over
frequency**. No LLM was involved. N/O use the real recommendation function with an enabled
inbox and fixed midday clock: two unnecessary interventions suppressed, two useful ones
delivered. These are deterministic trigger checks, not measurements of interruption value.

### Performance and regression

One local run on the fixture: existing mean retrieval/answer 3.48/3.54 ms, temporal
0.70/1.13 ms including gate skips. A 256-document index took 11.48 ms cold, 1.61 ms median
across ten warm calls. After one edit and one removal it encoded just one document and
dropped the removed ID. CI checks invalidation, not machine-specific speed. No persistent
cross-request cache, large-workspace load test, or production latency claim. Initial web JS
went from 535.61 to 422.70 kB minified by loading the private module separately (130.36 kB);
this reduces the public entry size, **not** total bytes for a private session.

## Optional external compatibility (no external scores)

Checked public publisher documentation and schemas. License labels below refer to those
specific distribution pages. Use only locally authorized copies under the applicable terms.
The [offline adapters](../scripts/adaptive_datasets.py) accept one decoded object per JSONL
line, never download data or load it into personal memory. CLI requires --authorized and
prints counts only. For example:

```bash
.venv/bin/python scripts/adaptive_datasets.py longmemeval /path/to/authorized.jsonl --authorized
```

- [LongMemEval cleaned](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned)
  (MIT): aligned session IDs and turns; omit answer flags and separate evidence labels.
- [LoCoMo](https://github.com/snap-research/locomo)
  ([CC BY-NC 4.0](https://github.com/snap-research/locomo/blob/main/LICENSE.txt)):
  conversation sessions and answer-bearing QA rows; skip missing answers, no visual scoring.
- [PersonaMem v1](https://huggingface.co/datasets/bowen-upenn/PersonaMem)
  (MIT): question, raw options, shared-context ID and end index. No automatic context join.
- [PersonaMem-v3](https://huggingface.co/datasets/bowen-upenn/PersonaMem-v3)
  (CC BY-NC 4.0): timestamped event summaries only; not interchangeable with v1 QA.
- [HorizonBench](https://huggingface.co/datasets/stellalisy/HorizonBench)
  (CC BY 4.0): decoded benchmark rows with a prompt and five JSON options; exclude
  option values and hold the correct letter separately.

Only invented schema examples were tested. No raw dataset was bundled, scored or evaluated
for label quality. Pin an authorized revision and validate its full format, context boundaries,
licenses, and native scoring procedure before publishing any external result.

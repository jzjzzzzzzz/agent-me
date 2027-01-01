# Learnable time geometry · 时间语义流形实验

[Design locked before grading](PLAN.md) · [Frozen questions](../../course/fixtures/time_manifold/turns.json)
· [Product integration](../../docs/TWIN_ATLAS.md#learned-time-reasoning)

The learned model is **off by default**. It improved both primary aggregate
metrics on a bilingual surface holdout, but did not beat a flat classifier
on the predeclared compositional test. All 15 fully correct dialogues were
English. It is a candidate for research, not evidence of general SOTA.

**中文摘要**：本轮没有增加词表匹配规则。用 268 句追问和 276 句日期计算样例训练小型投影。
冻结题面后才训练，冻结算法后才评分。新模型比 #261 多命中 54 道追问、77 道时间题，
但 64 道“移动到另一条再读星期”的组合题仍只对 18 道，未过默认上线门槛。
关闭模型可复现基线。训练不读取个人资料，也不随使用自动更新。

## What was learned

1. Start with generic Unicode word, character and local n-gram features.
   No new linguistic triggers. Fit separate maps for episodic actions
   and standalone date arithmetic. The bilingual [episode pairs](teach.tsv)
   and [unit frames](calendar.tsv) are development supervision, not
   patterns queried at runtime. The latter expand over four civil units.
2. Predict an operation and signed stride separately. The operation
   coordinates are normalized and compared to unit axes. Nonzero strides
   ±1 and ±2 map to points on a circle, (sign × √3/2, ±1/2), with the
   second coordinate positive for one step. Zero displacement is the
   origin, not another angle. Reflection in the sign coordinate reverses
   motion. This is a learned map onto a prescribed product geometry with
   a no-move state, not discovery of intrinsic curvature.
3. [Fit](train.py) by regularized least squares on both the labeled rows
   and their aligned language differences, with a zero target for each
   difference. Equivalently minimize squared prediction error plus
   0.3025 × paired disagreement and 0.30 × squared weight norm. Quantize
   once to int8. A matched flat head uses one class per **observed pair**
   of operation and stride; same labels, data, regularizer and feature map.
   No weekday training record has a nonzero stride. The factor head can
   compose an observed weekday intent with a learned move, whereas flat
   still has the original #261 executor but no such learned joint class.
4. [Runtime](../../backend/app/temporal_metric.py): check evidence magnitude,
   angular margin and phase separation. Weak coordinates can abstain.
   An existing explicit time selector is not replaced. Preserve explicit
   ranks, dates, conflicts, the current scope and live revision checks.
   A comparison does not advance the cursor. A learned interpretation
   is not itself evidence. The underlying #261 parser and compass still
   exist: this is not an end-to-end replacement or a pretrained LM.
   Arithmetic and source verification remain deterministic.

## New dialogue holdout

32 paired calendars × two languages × 12 turns, 768 total. 128 fixed
date/tag anchors, 640 local single draws from
[Qwen3 4B Instruct 2507 4bit](https://huggingface.co/mlx-community/Qwen3-4B-Instruct-2507-4bit/tree/50d427756c6b1b2fe0c0a10f67fbda1fc8e82c1b).
No personal data. The designer knew the program and source sentences.
Only the actual rewrites were unseen. The learner saw neither these turns
nor test calendars. One rollout per dialogue, serializing its own trail,
without oracle repairs. Subjects and occurrence days jointly identify
witnesses. A gap requires both endpoints, in order, and a correct day
count; weekday requires the matching source and ISO number. A miss may
propagate downstream. Aside/orphan controls only require zero direct
event sources, not a correct response about the unrelated subject.

| Metric | #261 / disabled | Flat | Factor |
| --- | ---: | ---: | ---: |
| Navigation @1 | 59/192 | 80/192 | **113/192** |
| Calendar reasoning with evidence | 83/320 | 109/320 | **160/320** |
| Gap | 31/128 | 49/128 | 78/128 |
| Weekday at current position | 34/128 | 42/128 | 64/128 |
| Move + weekday | 18/64 | 18/64 | 18/64 |
| Aside + orphan controls | 128/128 | 128/128 | 128/128 |
| All turns including fixed anchors | 398/768 | 445/768 | 529/768 |
| Whole 12-turn dialogues | 1/64 | 5/64 | 15/64 |

| #261 → factor | Chinese | English |
| --- | ---: | ---: |
| Navigation | 8 → 17 / 96 | 51 → 96 / 96 |
| Temporal | 4 → 18 / 160 | 79 → 142 / 160 |
| Compound | 1 → 1 / 32 | 17 → 17 / 32 |
| Complete dialogues | 0 → 0 / 32 | 1 → 15 / 32 |

Difference vs #261: **+28.1 pp** (paired 95% percentile interval
+17.7 to +38.5) navigation; **+24.1 pp** (+18.4 to +29.7) temporal.
54 and 77 fixed respectively, none previously correct lost on these two
metrics. Versus flat: +17.2 pp (+8.3 to +26.6; 36 fixed, 3 lost) and
+15.9 pp (+10.9 to +21.6; 51 fixed, 0 lost). Intervals resample whole
bilingual calendar pairs, 5,000 draws, not 768 independent questions.

All scored navigation and temporal strings differ after case, punctuation
and Unicode normalization from the episode training sentences and the
four #261 draws. That does **not** mean independent wording: there are
only 24 distinct normalized English time questions in 160 turns.
The paraphraser sometimes erased intent. For instance, 23 of 32 Chinese
first weekday reads became “哎，那天是几号啊？”. Returning a month day
rather than a weekday can be appropriate, but was scored wrong by the
original program. On the learned run 60 navigation turns had no direct
match; 119 temporal turns lacked a numeric result. Do not attribute
all errors to drift, or the aggregate improvement to arithmetic alone.
The learned route supplied fields on 99 turns; recovery can help later
turns where the model no longer fires.

### Locked-model controls, after opening the holdout

[Control script](controls.py). Not further blind results. On the developer
seed wording before paraphrase, navigation was 96 → 192/192 and temporal
160 → 320/320. For a second diagnosis use fixed bilingual carriers with
explicit temporal relations, reflect every anchor and target within
each topic and recalculate the gold dates and gaps. Require both a
trajectory **and its mirror** to pass at the same position.

| Paired pass | #261 | Flat | Factor |
| --- | ---: | ---: | ---: |
| Navigation | 123/192 | **180/192** | 135/192 |
| Temporal | 181/320 | **219/320** | 207/320 |
| Compound | 36/64 | 36/64 | **45/64** |
| Complete pairs | 11/64 | 13/64 | **14/64** |

The flat head is stronger on two of these controls. The control does
not replace the zero compound gain on the original blind run.

## External transfer · no synthetic calendar prompts in scoring

[MultiTempBench repository, pinned CSV revision](https://github.com/ahmadk230/MultiTempBench/tree/9bef7e40fc940aa66a5bba2409b455386e2f6e94)
· [paper](https://aclanthology.org/2026.findings-emnlp.2149/).
The public files, not another release, define the population here. Use
only ISO Date_arithmetic with one valid ISO date and one separate integer.
The solver does not see the Answer. No rows removed for bad labels,
unsupported operations or abstentions. Compare exact answer strings.

| Source | Eligible / ISO | ISO targets | Reachable* | Flat correct | Factor correct | Factor abstain |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Chinese | 70/250 | 41 | 30 | **20** | 10 | 57 |
| English | 134/250 | 71 | 63 | 17 | **48** | 79 |

*Reachable is a post-hoc ceiling, not the denominator:* try both signs
and all four calendar units on the two given operands. Some questions
ask for numbers or require operations outside this calculator.
Factor lost 10 previously correct Chinese answers and gained 31 English
ones. No prior standalone calculator in #261. These are **not** official
benchmark numbers. No upstream CSV or questions redistributed.

## Reproduce offline

The saved utterances, trained chart and scorer are sufficient; no GPU,
model service or NumPy needed to replay the dialogue test. Use the repo
Python environment after setup; Python 3.12 was used. Keep the historical
backend separate. The original raw #261 predictions and off predictions
had identical SHA-256 hashes. Numerical ties in ordinary fallback retrieval
may vary across environments.

```sh
out=$(mktemp -d)
py="$PWD/.venv/bin/python"
s=scripts/time_manifold/evaluate.py
git archive 331e4f0664a65da952db3046f8aa602d5bf2cac3 backend | tar -x -C "$out"
PYTHONPATH="$out/backend" "$py" "$s" pr261 "$out" > "$out/pr261.json"
for mode in off flat factor; do
  PYTHONPATH=backend "$py" "$s" "$mode" "$out" > "$out/$mode.json"
  PYTHONPATH=backend "$py" scripts/time_manifold/controls.py "$mode" > "$out/$mode-control.json"
done
PYTHONPATH=backend "$py" "$s" report "$out" > "$out/results.json"
```

For external evaluation, put the two pinned files `MultiTempBench_Chinese.csv`
and `MultiTempBench_English.csv` under `$out` as `Chinese.csv` and
`English.csv`. The scorer checks their hashes.

```sh
PYTHONPATH=backend "$py" "$s" dates "$out" > "$out/dates.json"
PYTHONPATH=backend "$py" "$s" date_score "$out"
```

Optional training in a separate NumPy 1.26.4 environment:
`VECLIB_MAXIMUM_THREADS=1 python scripts/time_manifold/train.py "$out/model.json"`.
Same-machine retrain was byte-identical to the 188 KiB JSON; floating-point
ties can vary across BLAS implementations. Never refit with the exposed
holdout. The original sampling script `worlds.py` needs local MLX weights;
a new sample is not a reproduction of the scored utterances.

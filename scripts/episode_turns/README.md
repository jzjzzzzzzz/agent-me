# Episode turns · 中英文追问与时间推理

[Try it / 在分身中试用](../../docs/TWIN_ATLAS.md#follow-a-timeline) ·
[Evaluation design and amendments](PLAN.md) ·
[Frozen utterances](../../course/fixtures/episode_turns)

**What improved?** A second topic no longer has to erase the first position.
On a new direction test, adding sparse contrast axes recovered 13 of 192
context turns without losing a previously correct one. There were still
**zero perfect ten-turn conversations** on that test. This is local,
tag-scoped, supervised by example phrases, and not evidence of SOTA.

**怎么看分数？** 问“上一条”要找到正确话题、正确日期的原文；问相隔几天还要同时给对两条证据。
测试用虚构日记和本地小模型改写，不是人工对话。开发者知道题型，不知道冻结的改写结果。
同一套题不能既用来修算法，又称为新盲测。下文分开列出首次结果和修订后回放。

## Four first runs, not one leaderboard

24 paired worlds per suite, two languages per world. Each journal contains
two interleaved series. Every turn receives its own text, never a gold
position or answer. A/B/C have 9 turns per dialogue, D has 10.
The context column excludes anchors, arithmetic, and absence controls.
**Context** = first matching topic and day on steps, jumps and returns.
**Math** = days between two dates with both witnesses in order, or ISO
weekday with the right witness. **Chain** = every turn passed, including
no direct event on negative controls. See [scorer](score.py). The anchors
in D are fixed; all other D turns and every A/B/C turn were rewritten once.
The speaker is a surface generator, not a grader.

| First grading | Baseline → candidate | Context | Math | Chain (candidate) |
| --- | --- | ---: | ---: | ---: |
| A · Qwen, noisy | #260 → bookmark v1 | 5 → 14 / 192 | 0 → 10 / 96 | 0 / 48 |
| B · Qwen, different prompt and program | #260 → same v1 | 0 → 137 / 192 | 0 → 68 / 96 | 21 / 48 |
| C · Liquid, interruptions | v1 → parked bookmarks v2 | 22 → 32 / 168 | 7 → 11 / 96 | 1 / 48 |
| D · Qwen, earlier/later | v2 → v2 + geometry | 54 → 67 / 192 | 19 → 24 / 96 | 0 / 48 |

- Pre-merge 1bb2bda has no Atlas. Its personal answer route and the same
  route at #260 returned identical evidence predictions on A and B:
  0/192 context hits on both. #260's new Atlas improved this to 5/192
  on A and 0/192 on B. Using the same query under a new route is not an
  in-place upgrade of chat. Old builds have no typed arithmetic output;
  zero here denotes missing functionality as well as failures.
- A: +4.7 percentage points vs Atlas (paired 95% interval +2.1 to +7.3).
  Against prepending the last topic, +1.6 (−2.6 to +5.7). On **98/120**
  untagged English movement/arithmetic prompts the model added hashtags;
  35 added a 20xx year. No items were repaired or removed.
- B: +71.4 points vs Atlas (+68.2 to +74.0). With one bookmark instead
  of four, 89/192; no bookmarks, 0/192. The Chinese weekday prompt became
  a date-of-month question in all 24 dialogues. We kept the original
  targets; the resolver should not return a weekday to game that label.
  A and B differ in generator prompt, program and data, not solver.
- C: the preregistered return metric rose from 0/48 to 6/48 (4/24 after
  an unrelated profession question; 2/24 after a date read). No direct
  episode on 24/24 orphan steps with either version. Some rewritten
  questions became statements or lost the direction. The step count
  differs by stratum; use raw micro counts, not the macro bootstrap point,
  for the 168 context turns.
- D: #260 scored 0/192 context. Geometry off reproduces v2. On vs off:
  Chinese 6 → 19 / 96, English 48 → 48 / 96. +6.8 points (+3.1 to +10.9),
  **13 fixed, 0 harmed**. Weekday 12 → 12 / 48, gap 7 → 12 / 48, no event
  for 96/96 controls in either mode. All turns 265 → 283 / 480.
  The numeric gain can be mediated by a better earlier anchor; the day
  arithmetic itself did not change. The effect is not universal.

Intervals resample whole paired worlds (4,000 draws, 95% percentile).
They capture world variability, not uncertainty across prompts or people.
There are repeated phrasings; treating turns as IID would be misleading.
Tags and temporal operations are intentionally prominent. These are not
official benchmark scores or a test of untagged, open-domain conversation.

### Replay of the shipping path (not four new blind tests)

| Set | #260 context | Without geometry | With geometry | Chinese / English hits | Math | All turns |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 5 | 26 | 26 / 192 | 24 / 2 | 16 / 96 | 149 / 432 |
| B | 0 | 184 | 184 / 192 | 91 / 93 | 68 / 96 | 393 / 432 |
| C | 0 | 32 | 49 / 168 | 15 / 34 | 20 / 96 | 203 / 432 |
| D | 0 | 54 | 67 / 192 | 19 / 48 | 24 / 96 | 283 / 480 |

A/B informed v2; C was open before designing D. On C replay geometry
fixed 19 and **lost 2** context hits. Keep the off switch. The next
priority is to distinguish an underspecified step from a comparison,
and evaluate new, independently human-labeled utterances, not add
exceptions for these strings.

## External dates without a paraphraser

[Microsoft Recognizers-Text at da7edcff](https://github.com/microsoft/Recognizers-Text/tree/da7edcff59f669b2a460ab9d400e36298f0d658e/Specs/DateTime).
On unique unambiguous DateParser input/day pairs: Chinese **19/42**
(23 abstentions), English **29/97** (58 abstentions, 10 wrong dates).
This tests a day resolver on full inputs, not Microsoft software.
[Separate DateTimeModel control](transfer.py): exclude old spans,
unresolved targets and future dates. Use each remaining day expression
as an elliptical second question for each of two topics sharing a
calendar. #260: 0/8 zh, 0/96 en. Current: **8/8 zh, 16/96 en**.
Only four distinct Chinese and 48 English span/day pairs; not 104
independent examples. No generalization claim from the Chinese subset.

## Reproduce

From the repository root with the normal Python environment. No network
or ML dependencies for the saved utterances. Use Python 3.12 and the
same working tree for scripts and fixtures. Historical Git objects must
be available (1370865 has the same tree as PR head 3ab097d). Temporary
stores are fresh per dialogue. UUID tie order in ordinary retrieval can
vary; compare the counts rather than raw file bytes.

```sh
out=$(mktemp -d)
py="$PWD/.venv/bin/python"
s=scripts/episode_turns/score.py
for rev in 1bb2bda 1370865; do
  mkdir "$out/$rev"
  git archive "$rev" backend | tar -x -C "$out/$rev"
done
for test in a b c d; do
  opts=""
  case "$test" in
    b) opts=--replication ;;
    c) opts=--interruptions ;;
    d) opts=--compass ;;
  esac
  mkdir "$out/$test"
  PYTHONPATH="$out/1bb2bda/backend" "$py" "$s" personal $opts > "$out/$test/personal.json"
  PYTHONPATH="$out/1370865/backend" "$py" "$s" atlas $opts > "$out/$test/atlas.json"
  for mode in off thread; do
    PYTHONPATH=backend "$py" "$s" "$mode" $opts > "$out/$test/$mode.json"
  done
  "$py" "$s" report "$out/$test/"*.json $opts
done
```

For the first runs use the same archive procedure with 1f69841 (v1)
and 529b4ac (v2), mode `thread`. The `one` and `solo` ablations keep
one or zero bookmarks. `carry` is a #260 last-topic baseline. `--seed`
is for development only. To run external tests, place upstream
`Specs/DateTime/{Chinese,English}/DateParser.json` at
`$out/{Chinese,English}.json`, and corresponding `DateTimeModel.json`
at `$out/extra/{Chinese,English}.json`. The scripts check all four hashes.

```sh
PYTHONPATH=backend "$py" "$s" dates "$out"
PYTHONPATH=backend "$py" scripts/episode_turns/transfer.py "$out" thread
```

Speaker scripts are optional sampling history. Run `worlds.py` with a local
MLX model directory and the same suite option in an isolated MLX environment.
A fresh draw is not the saved benchmark. No personal data or weights in Git.

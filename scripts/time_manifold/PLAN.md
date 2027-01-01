# Pre-grading design · learned episode geometry

Baseline is PR #261 head 331e4f0664a65da952db3046f8aa602d5bf2cac3. No
new word triggers in the runtime. Fit only on the separate bilingual
development corpus, no personal data. Represent a temporal program by its
action and signed displacement. Withhold all weekday + movement examples
from training. The arithmetic execution and the revision-bound selection
logic are shared. Compare against (1) unmodified #261, (2) disabled on the
new tree, (3) a flat classifier using the same examples and feature map,
and (4) the factorized geometry. Publish all four, including regressions.

## A. Transfer on previously ungraded surfaces

32 independent worlds × two languages × 12 turns. Two fixed, explicit
anchors per dialogue. Three navigation turns (one step, named resume
and two-position jump); five date questions (two calendar-day gaps, two
weekday reads and one weekday read requiring a move); aside and orphan
controls. Gaps do not move focus. Reading another entry's weekday does.
The full 16 direction combinations occur twice; topics, calendars and
language surfaces are new. The development team knows the task grammar
and seeds, not the sampled wording at training. Generate one unedited local
Qwen3-4B-Instruct-2507-4bit draw per non-anchor turn, seed 945831, without
passing answers, app or classifier. No rejection/re-ranking of draws.
Count semantic drift as a failure under the intended labels. Check lexical
duplication and publish an exact-text-unseen slice too. This is a surface
holdout on a designed program, not independent human annotation.

Primary: exact first (tag, occurrence day) on the three navigation turns
and exact integer with the correct ordered source(s) on all five temporal
turns. Also report compound reads separately, no direct events on controls,
all-turn accuracy and perfect chains. No hint, teacher forcing or oracle
recovery. Paired 95% percentile intervals resampling 32 whole bilingual
worlds, 5000 draws. Report both directions of change. Do not enable
by default unless BOTH primary lower bounds are positive vs #261,
controls and chain counts do not fall, and compound accuracy exceeds flat.
Otherwise keep a visible opt-in switch. No refit on evaluation data.

## B. Independent date transfer

[MultiTempBench](https://github.com/ahmadk230/MultiTempBench/tree/9bef7e40fc940aa66a5bba2409b455386e2f6e94)
English and Chinese CSV. At design time only counts and field formats
were inspected. No training, answer-specific adjustments or redistributed
CSV. Select all ISO Date_arithmetic rows with one valid YYYY-MM-DD operand
and exactly one other unsigned integer. No filtering by answer, language
difficulty or operation. Exact ISO day in the Answer column, including
failures where the target isn't an ISO day. Report coverage of all
250 ISO rows per language, and an arithmetic oracle ceiling over ± days,
weeks, months and years for the two visible operands. This is not the
full benchmark. The old version lacks standalone date calculation;
compare to the same callable with a learned flat head, not only zero.
The calculator is not a claim about personal events.


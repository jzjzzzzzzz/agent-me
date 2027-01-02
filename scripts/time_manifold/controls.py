"""Post-lock diagnostic only. Fixed meanings, matched position reversals; not a new blind score."""

from __future__ import annotations

import json
import sys
from collections import Counter
from random import Random

from evaluate import MATH, NAV, predict
from worlds import PAIRS, world


def reflect(cards, turns):
    # Reflect query targets inside each series, not wall-clock time.
    series = {n: sorted(d for name, d, _ in cards if name == n) for n, _, _ in cards}
    other = []
    for op, text, refs, number in turns:
        mirrored = []
        dates = []
        for name, stamp in refs:
            days = series[name]
            d = days[-1 - [str(day) for day in days].index(stamp)]
            dates.append(d)
            mirrored.append([name, str(d)])
        if op == "gap":
            number = abs((dates[0] - dates[1]).days)
        if op in ("weekday", "compound"):
            number = dates[0].isoweekday()
        other.append((op, text, mirrored, number))
    return other


def protected(i, lang, turns):
    """Paired manual operators with identical carriers across the two directions."""
    rng = Random(871331 + i)

    def tr(zh, en):
        return zh if lang == "zh" else en

    intro = tr(
        ["对了，", "我想核实一下，", "还有啊，", "看完那一页了，", "麻烦你说说，", ""],
        [
            "One quick thing: ",
            "While we're here, ",
            "Out of curiosity, ",
            "Just checking: ",
            "By the way, ",
            "",
        ],
    )

    def relation(left):
        pairs = tr(
            [
                ("紧挨着它的前一份", "紧挨着它的后一份"),
                ("时间稍早的那一次", "时间稍晚的那一次"),
                ("之前那条记录", "之后那条记录"),
                ("上一回", "下一回"),
            ],
            [
                ("the preceding note", "the following note"),
                ("the one just before it", "the one just after it"),
                ("the immediately older entry", "the immediately newer entry"),
                ("the previous record", "the next record"),
            ],
        )
        return rng.choice(pairs)[0 if left else 1]

    for j, (kind, text, refs, _) in enumerate(turns):
        prefix = rng.choice(intro)
        if kind == "anchor":
            yield "#" + refs[0][0] + " " + refs[0][1]
        elif kind == "step":
            rel = relation(refs[0][1] < turns[0][2][0][1])
            yield prefix + tr(f"我想翻翻{rel}。", f"can you pull up {rel}?")
        elif kind == "gap":
            rel = relation(refs[1][1] < refs[0][1])
            yield prefix + tr(
                f"这次和{rel}之间差多少天？", f"how many days between this and {rel}?"
            )
        elif kind == "weekday":
            yield prefix + tr("这天是星期几？", "what day of the week was it?")
        elif kind == "compound":
            rel = relation(refs[0][1] < turns[4][2][0][1])
            yield prefix + tr(f"{rel}是周几来着？", f"which weekday was {rel} on?")
        elif kind == "resume":
            tag = refs[0][0]
            yield prefix + tr(
                f"接着聊刚才的#{tag}。", f"let's return to the #{tag} discussion."
            )
        elif kind == "jump":
            back = refs[0][1] < turns[7][2][0][1]
            yield prefix + tr(
                "再往前找两条。" if back else "再往后找两条。",
                "go two entries back." if back else "go two entries forward.",
            )
        else:
            yield text


def judge(predictions, turns):
    results = {}
    for j, (p, (op, _, refs, value)) in enumerate(zip(predictions, turns, strict=True)):
        correct = p["sources"][: len(refs) or 1] == refs
        if op in MATH:
            correct &= p["number"] == value and p["kind"] == (
                "gap" if op == "gap" else "weekday"
            )
        results[j] = correct
    return results


def run(mode):
    summary = Counter()
    for i in range(len(PAIRS)):
        for lang in ("zh", "en"):
            cards, turns = world(i, lang)
            variants = [turns, reflect(cards, turns)]
            answers = []
            for seq in variants:
                preds = predict(cards, list(protected(i, lang, seq)), lang, mode)
                answers.append(judge(preds, seq))
            for j, (op, _, _, _) in enumerate(turns):
                group = "nav" if op in NAV else "time" if op in MATH else op
                summary[group + "_total"] += 1
                summary[group + "_both"] += all(a[j] for a in answers)
                if op == "compound":
                    summary["compound_both"] += all(a[j] for a in answers)
            summary["chains_both"] += all(all(ans.values()) for ans in answers)
            seed = judge(predict(cards, [q for _, q, _, _ in turns], lang, mode), turns)
            for j, (op, _, _, _) in enumerate(turns):
                if op in NAV + MATH:
                    group = "nav" if op in NAV else "time"
                    summary["seed_" + group] += seed[j]
    return summary


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1]), indent=2, sort_keys=True))

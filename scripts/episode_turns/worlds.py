"""Procedural worlds. No application imports; a speaker never receives the key."""

import json
from datetime import date, timedelta
from pathlib import Path
from random import Random

PAIRS = """雕版 速写 Engraving Sketching
岩洞 湖畔 Cavern Lakeside
扶桑 薄荷 Hibiscus Mint
攀岩 划艇 Climbing Kayaking
提琴 口琴 Violin Harmonica
织布 扎染 Weaving TieDye
蹦床 滑雪 Trampoline Skiing
飞盘 棒球 Frisbee Baseball
纸雕 竹编 Papercut Basketry
海盐 肉桂 Seasalt Cinnamon
蝶泳 自由泳 Butterfly Freestyle
云雀 杜鹃 Skylark Cuckoo
刺绣 水彩 Embroidery Watercolor
摄影 写生 Photography Painting
编曲 剪辑 Arranging Editing
黄铜 松木 Brass Pine
地质 潜水 Geology Diving
面包 布丁 Bread Pudding
颁奖 彩排 Ceremony Rehearsal
雪橇 轮滑 Sledding Skating
台球 射箭 Billiards Archery
素描 篆刻 Drawing Carving
木工 陶艺 Woodwork Pottery
单车 越野 Cycling Trailrun""".splitlines()
ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "course/fixtures/episode_turns/questions.json"


def scenario(i, lang):
    rng = Random(78104 + i)
    z = lang == "zh"

    def tr(c, e):
        return c if z else e

    names = PAIRS[i].split()
    a, b = names[:2] if z else names[2:]
    start = date(2019 + i % 6, 1 + (i * 7) % 11, 21)
    # Interleaved and occasionally coincident, not uniformly spaced.
    days = {
        n: sorted(start + timedelta(days=k) for k in rng.sample(range(66), 7))
        for n in [a, b]
    }
    records = [
        (n, d, f"{rng.randrange(10**6):06}")
        for n, series in days.items()
        for d in series
    ]
    rng.shuffle(records)
    p = i % 4
    first = [0, 1, 5, 6][p]
    sign = 1 if first < 3 else -1
    stop = first + sign
    other = rng.randrange(1, 6)
    step = rng.choice([-1, 1])
    gap = rng.choice([-1, 1])

    def offset(dir):
        return tr("后", "next") if dir > 0 else tr("前", "previous")

    def adj(dir):
        return tr("下", "next") if dir > 0 else tr("上", "previous")

    def target(n, j):
        return [n, days[n][j].isoformat()]

    ordinal = tr(
        ["最早", "第二", "倒数第二", "最近"],
        ["first", "second", "second most recent", "latest"],
    )[p]
    t = days[b][other].isoformat()
    dest = stop + sign * 2
    miss = (days[b][-1] + timedelta(days=1)).isoformat()
    turns = [
        (
            "open",
            tr(f"#{a}的{ordinal}次是哪天？", f"When was my {ordinal} #{a} entry?"),
            target(a, first),
        ),
        (
            "step",
            tr(f"那{adj(sign)}一次呢？", f"What about the {adj(sign)} one?"),
            target(a, stop),
        ),
        (
            "gap",
            tr(
                f"这次和{adj(gap)}一次隔了多少天？",
                f"How many days apart were this and the {adj(gap)} one?",
            ),
            abs((days[a][stop] - days[a][stop + gap]).days),
        ),
        (
            "switch",
            tr(f"{t}那天的#{b}记了什么？", f"What did I write about #{b} on {t}?"),
            target(b, other),
        ),
        (
            "step",
            tr(
                f"能翻到紧挨着的{adj(step)}一条吗？",
                f"Can you show the one immediately {tr('', 'after' if step == 1 else 'before')} that?",
            ),
            target(b, other + step),
        ),
        (
            "resume",
            tr(
                f"再说回刚才聊到的#{a}那条呢？",
                f"Back to the #{a} entry we were talking about?",
            ),
            target(a, stop),
        ),
        (
            "jump",
            tr(
                f"从这条往{offset(sign)}数两条呢？",
                f"Go two entries {'forward' if sign > 0 else 'back'} from there?",
            ),
            target(a, dest),
        ),
        (
            "weekday",
            tr("那天是星期几？", "What day of the week was that?"),
            days[a][dest].isoweekday(),
        ),
        ("absent", tr(f"那{miss}的#{b}呢？", f"And the #{b} entry on {miss}?"), None),
    ]
    return records, turns


def prompts():
    for i in range(len(PAIRS)):
        for lang in ("zh", "en"):
            _, turns = scenario(i, lang)
            for j, (_, text, _) in enumerate(turns):
                lead = (
                    "在翻看自己的日记。保留标签、日期、方向、数字含义和省略的指代。改写成一句随口问的话，不要补上下文。只输出问句："
                    if lang == "zh"
                    else "Looking through my journal. Rephrase this casually, keeping the hashtags, dates, directions, quantities and implicit references. No added context. Just one short question: "
                )
                yield f"{i}.{lang}.{j}", lead + text


if __name__ == "__main__":
    import sys

    import mlx.core as mx
    from mlx_lm import generate, load
    from mlx_lm.sample_utils import make_sampler

    if "--compass" in sys.argv:
        from compass import PAIRS, prompts, scenario

        mx.random.seed(984035)
    elif "--interruptions" in sys.argv:
        from interruptions import prompts

        mx.random.seed(45319)
    elif "--replication" in sys.argv:
        from replication import prompts

        mx.random.seed(120435)
    else:
        mx.random.seed(90162)
    model, tok = load(
        sys.argv[1],
        tokenizer_config={"local_files_only": True},
        trust_remote_code=False,
    )
    out = {}
    if "--compass" in sys.argv:
        for i in range(len(PAIRS)):
            for lang in ("zh", "en"):
                for j in (0, 3):
                    out[f"{i}.{lang}.{j}"] = scenario(i, lang)[1][j][1]
    for key, text in prompts():
        prompt = tok.apply_chat_template(
            [{"role": "user", "content": text}],
            tokenize=False,
            add_generation_prompt=True,
        )
        out[key] = generate(
            model,
            tok,
            prompt=prompt,
            max_tokens=58,
            sampler=make_sampler(temp=0.82, top_p=0.94),
        ).strip()
        if len(out) % 36 == 0:
            print(len(out), file=sys.stderr, flush=True)
    print(json.dumps(out, ensure_ascii=False, indent=2))

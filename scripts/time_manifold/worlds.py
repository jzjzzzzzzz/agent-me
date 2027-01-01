"""Independent bilingual episode generator: no imports from the solver/training code."""

from datetime import date, timedelta
from pathlib import Path
from random import Random

ROOT = Path(__file__).resolve().parents[2]
SURFACES = ROOT / "course/fixtures/time_manifold/turns.json"
PAIRS = """风帆 南瓜 Sailing Pumpkin
荧光 试音 Glow Soundcheck
蜂巢 飞行 Beehive Flight
石墨 花圃 Graphite Flowers
秋千 朗读 Swing Readings
鹦鹉 拼花 Parrot Mosaic
碧玉 幕布 Jade Curtain
龙眼 红薯 Longan Yam
桦树 溪流 Birch Stream
翻译 试装 Translation Fitting
芦苇 红木 Reed Redwood
棉花 放映 Cotton Screening
河道 拓片 Canal Rubbings
桥牌 演讲 Bridgeclub Talks
荷花 座谈 Lotus Roundtable
投影 珐琅 Projection Enamel
防沙 防洪 Sandbreak Floods
兜风 熏香 Driving Incense
壁画 雀斑 Mural Freckles
琴弦 石窟 Strings Grotto
地形 雾凇 Terrain Frost
曲谱 苔藓 Scores Moss
台灯 喷绘 Lamps Airbrush
铃鼓 芭蕉 Tambourine Plantain
狗舍 猫屋 Kennel Cattery
壁球 滑翔 Squash Gliding
兰花 锣鼓 Orchid Percussionist
校刊 魔术 Gazette Magic
蔷薇 滑板 Briar Skateboard
温泉 采样 Springs Sampling
草原 高塔 Prairie Tower
刺梨 傣舞 Pear Folkdance""".splitlines()


def world(i, lang):
    rng = Random(307743 + i)
    zh = lang == "zh"

    def tr(z, e):
        return z if zh else e

    labels = PAIRS[i].split()
    a, b = labels[:2] if zh else labels[2:]
    base = date(2017 + i % 8, 1 + i % 9, 22)
    days = {
        t: sorted(base + timedelta(days=d) for d in rng.sample(range(95), 12))
        for t in (a, b)
    }
    rows = [(n, d, str(rng.randrange(10**9))) for n in days for d in days[n]]
    rng.shuffle(rows)
    pos, other = rng.sample(range(4, 8), 2)
    u, v, w, t = [1 if i & (1 << k) else -1 for k in range(4)]

    def ref(name, j):
        return [name, days[name][j].isoformat()]

    def neighbor(d):
        return (
            tr("之前那笔", "one immediately before it")
            if d < 0
            else tr("之后那笔", "one immediately after it")
        )

    def gap(name, j, d):
        return (
            "gap",
            tr(
                f"跟{neighbor(d)}之间过了多少天？",
                f"How many days separate it and the {neighbor(d)}?",
            ),
            [ref(name, j), ref(name, j + d)],
            abs((days[name][j] - days[name][j + d]).days),
        )

    def when(name, j, query, label="weekday"):
        return (label, query, [ref(name, j)], days[name][j].isoweekday())

    def open_at(name, j):
        return ("anchor", f"#{name} {days[name][j]}", [ref(name, j)], None)

    def step(d):
        return tr(f"想再看看{neighbor(d)}。", f"Could I see the {neighbor(d)} as well?")

    pa = pos + v
    pb = other + w
    jump = pa + 2 * t
    return rows, [
        open_at(a, pos),
        gap(a, pos, u),
        ("step", step(v), [ref(a, pa)], None),
        when(a, pa, tr("那天是周几来着？", "What day of the week did it land on?")),
        open_at(b, other),
        when(
            b,
            pb,
            tr(
                f"{neighbor(w)}发生在星期几？",
                f"On what day of the week did the {neighbor(w)} take place?",
            ),
            "compound",
        ),
        gap(b, pb, -w),
        (
            "resume",
            tr(
                f"咱们回到之前谈的#{a}那件事。",
                f"Could we pick up where we left off with #{a}?",
            ),
            [ref(a, pa)],
            None,
        ),
        (
            "jump",
            tr(
                "从那儿向" + ("前" if t < 0 else "后") + "移动两个位置。",
                "Move two places "
                + ("backward" if t < 0 else "forward")
                + " from there.",
            ),
            [ref(a, jump)],
            None,
        ),
        when(a, jump, tr("是礼拜几呢？", "And what weekday would that be?")),
        (
            "aside",
            tr("另问一句，我是做什么工作的？", "By the way, what is my profession?"),
            [],
            None,
        ),
        ("orphan", step(-v), [], None),
    ]


def sample(model_dir):
    import json
    import sys

    import mlx.core as mx
    from mlx_lm import generate, load
    from mlx_lm.sample_utils import make_sampler

    model, tok = load(
        model_dir, tokenizer_config={"local_files_only": True}, trust_remote_code=False
    )
    mx.random.seed(945831)
    outputs = {}
    for i in range(len(PAIRS)):
        for lang in ("zh", "en"):
            _, items = world(i, lang)
            for j, (kind, seed, _, _) in enumerate(items):
                phrase = seed
                if kind != "anchor":
                    instruction = (
                        "用随口交谈的语气改写引号里的句子，意思保持一致。只输出一句，不要回答。\n原句：“你知道他住哪儿吗？”\n改写：他住哪儿来着？\n原句：“"
                        + seed
                        + "”\n改写："
                        if lang == "zh"
                        else 'Rewrite in casual conversational English, same meaning. Only one sentence, no answer.\nOriginal: "Do you know his address?"\nCasual: Where does he live again?\nOriginal: "'
                        + seed
                        + '"\nCasual:'
                    )
                    prompt = tok.apply_chat_template(
                        [{"role": "user", "content": instruction}],
                        tokenize=False,
                        add_generation_prompt=True,
                    )
                    phrase = generate(
                        model,
                        tok,
                        prompt=prompt,
                        max_tokens=52,
                        sampler=make_sampler(temp=0.78, top_p=0.93),
                    ).strip()
                outputs[f"{i}.{lang}.{j}"] = phrase
        print(i + 1, file=sys.stderr, flush=True)
    print(json.dumps(outputs, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    import sys

    sample(sys.argv[1])

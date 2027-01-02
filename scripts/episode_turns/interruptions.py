"""Cross-speaker test of an interruption vs a read-only calendar question."""

from datetime import date, timedelta
from random import Random

from worlds import FIX as A

FIX = A.with_name("interruptions.json")
PAIRS = """观鸟 纺纱 Birding Spinning
舞台 巴松 Stage Bassoon
航拍 庭院 Drone Courtyard
温室 橡木 Greenhouse Oak
朗诵 木偶 Recital Puppets
花艺 策展 Floristry Curating
瑜伽 篆书 Yoga Calligraphy
木桥 速滑 Bridge Speedskating
流星 云海 Meteor Clouds
棋社 马术 Chess Dressage
合影 采访 Portrait Interview
书展 盆景 Bookfair Bonsai
龙舟 灌溉 Dragonboat Irrigation
晨跑 露营 Jogging Camping
爬山 野花 Hiking Wildflowers
小品 鼓乐 Comedy Drumming
拉丁 风琴 Latin Organ
剪纸 布艺 Kirigami Fabrics
日出 木雕 Sunrise Woodcarving
马拉松 版画 Marathon Printmaking
地毯 歌剧 Carpet Musical
花园 录音 Orchard Recording
长笛 海报 Flute Poster
昆虫 品茶 Insects Tasting""".splitlines()


def scenario(i, lang):
    def say(c, e):
        return c if lang == "zh" else e

    names = PAIRS[i].split()
    a, b = names[:2] if lang == "zh" else names[2:]
    rng = Random(202771 + i)
    root = date(2016 + i % 10, 2, 17)
    dates = {
        n: sorted(root + timedelta(days=d) for d in rng.sample(range(53), 8))
        for n in (a, b)
    }
    rows = [(n, d, str(rng.randrange(10**8))) for n in dates for d in dates[n]]
    rng.shuffle(rows)

    def target(n, index):
        return [n, dates[n][index].isoformat()]

    def step(direction):
        return (
            say("下一个呢？", "What about the next one?")
            if direction > 0
            else say("上一个呢？", "And the previous one?")
        )

    j = rng.randrange(2, 6)
    d = rng.choice([-1, 1])
    k = j + d
    h = rng.choice([-1, 1])
    other = rng.randrange(1, 7)
    revisit = rng.choice([-1, 1])
    final = rng.choice([-1, 1])
    interruption = i % 2 == 0
    x = dates[a][j].isoformat()
    y = dates[b][other].isoformat()
    return rows, [
        (
            "open",
            say(f"看看{x}的#{a}。", f"Find the #{a} note dated {x}."),
            target(a, j),
        ),
        ("step", step(d), target(a, k)),
        (
            "gap",
            say(
                "与" + ("下一" if h > 0 else "上一") + "次隔了几天？",
                "How many days apart from the "
                + ("next" if h > 0 else "previous")
                + " entry?",
            ),
            abs((dates[a][k + h] - dates[a][k]).days),
        ),
        (
            "switch",
            say(f"那{y}的#{b}呢？", f"How about #{b} on {y}?"),
            target(b, other),
        ),
        (
            ("aside", say("我的职业是什么？", "What is my occupation?"), None)
            if interruption
            else (
                "read",
                say("这条是几号来着？", "What date was that again?"),
                target(b, other),
            )
        ),
        (
            "orphan" if interruption else "step",
            step(revisit),
            None if interruption else target(b, other + revisit),
        ),
        (
            "resume",
            say(f"说回刚才那条#{a}。", f"Back to the #{a} entry we discussed."),
            target(a, k),
        ),
        ("step", step(final), target(a, k + final)),
        (
            "weekday",
            say("那天是星期几呢？", "Which day of the week was that?"),
            dates[a][k + final].isoweekday(),
        ),
    ]


def prompts():
    for i in range(len(PAIRS)):
        for lang in ("zh", "en"):
            _, turns = scenario(i, lang)
            for j, (_, text, _) in enumerate(turns):
                prefix = (
                    "把这句话简短地换个说法，原意不变。只输出改写，不回答："
                    if lang == "zh"
                    else "Rephrase briefly without changing the meaning. Return only the paraphrase, not an answer: "
                )
                yield f"{i}.{lang}.{j}", prefix + text

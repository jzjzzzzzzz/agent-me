"""Protocol B: independent topics and operator order, unchanged solver."""

from datetime import date, timedelta
from random import Random

from worlds import FIX as FIRST

FIX = FIRST.with_name("replication.json")
PAIRS = """测绘 速读 Surveying Reading
慈善 供暖 Charity Heating
地铁 哑铃 Subway Dumbbells
矿石 琥珀 Minerals Amber
古筝 口译 Zither Interpreting
手语 冲浪 Signing Surfing
茶道 剑道 Chado Kendo
菜园 灯光 Garden Lighting
京剧 定格 Opera Stopmotion
天文 数独 Astronomy Sudoku
桨板 野餐 Paddleboard Picnic
救助 烘焙 Rescue Baking
树屋 花盆 Treehouse Planter
绳结 气球 Knots Balloons
团建 拓印 Retreat Rubbing
骑马 沙画 Riding Sandart
合奏 胶片 Ensemble Film
圆号 蜡染 Horn Batik
玫瑰 樱桃 Rose Cherry
风筝 舞蹈 Kites Dancing
评书 花灯 Storytelling Lanterns
星图 玻璃 Starmap Glass
拼图 串珠 Puzzle Beading
巡展 轮渡 Roadshow Ferry""".splitlines()


def scenario(i, lang):
    zh = lang == "zh"

    def say(c, e):
        return c if zh else e

    labels = PAIRS[i].split()
    a, b = labels[:2] if zh else labels[2:]
    rng = Random(221719 + i)
    start = date(2018 + i % 7, 1 + i % 9, 25)
    days = {
        t: sorted(
            start + timedelta(days=n)
            for n in rng.sample(range(100), rng.randrange(8, 14))
        )
        for t in (a, b)
    }
    rows = [(t, d, str(rng.randrange(10**7))) for t in days for d in days[t]]
    rng.shuffle(rows)

    def ref(t, j):
        return [t, days[t][j].isoformat()]

    def relative(step):
        return say("上一条", "previous one") if step < 0 else say("下一条", "next one")

    pos = rng.randrange(3, len(days[a]) - 3)
    step = rng.choice([-1, 1])
    anchor = pos + step
    # Walk two positions from the place visited before switching series.
    jump = rng.choice([-2, 2])
    reverse = rng.choice([True, False])
    ordinal = say("倒数第二", "second to last") if reverse else say("第二", "second")
    base = len(days[b]) - 2 if reverse else 1
    advance = rng.choice([-1, 1])
    compare = 1 if base + advance == 0 else -1
    k = base + advance
    gap = abs((days[b][k] - days[b][k + compare]).days)
    stamp = days[a][pos].isoformat()
    absent = (days[a][0] - timedelta(days=rng.randint(1, 31))).isoformat()
    return rows, [
        (
            "open",
            say(
                f"帮我找找#{a}在{stamp}的那条。",
                f"Show me the #{a} entry from {stamp}.",
            ),
            ref(a, pos),
        ),
        (
            "step",
            say(f"那{relative(step)}呢？", f"And the {relative(step)}?"),
            ref(a, anchor),
        ),
        (
            "weekday",
            say("那是周几来着？", "What weekday was that?"),
            days[a][anchor].isoweekday(),
        ),
        (
            "switch",
            say(
                f"换到#{b}，{ordinal}条是哪一条？",
                f"Switch to #{b}. What's the {ordinal} entry?",
            ),
            ref(b, base),
        ),
        (
            "step",
            say(
                f"我还想看看{relative(advance)}。",
                f"Can I also see the {relative(advance)}?",
            ),
            ref(b, k),
        ),
        (
            "gap",
            say(
                f"跟{relative(compare)}相隔多少天？",
                f"How many days apart from the {relative(compare)}?",
            ),
            gap,
        ),
        (
            "resume",
            say(f"回到刚才的#{a}那条。", f"Go back to the #{a} entry from earlier."),
            ref(a, anchor),
        ),
        (
            "jump",
            say(
                "从这儿往" + ("后" if jump > 0 else "前") + "翻两条呢？",
                "Move two entries "
                + ("ahead" if jump > 0 else "back")
                + " from there.",
            ),
            ref(a, anchor + jump),
        ),
        (
            "absent",
            say(
                f"有{absent}的#{a}记录吗？", f"Is there an entry for #{a} on {absent}?"
            ),
            None,
        ),
    ]


def prompts():
    for i in range(len(PAIRS)):
        for lang in ("zh", "en"):
            _, turns = scenario(i, lang)
            for k, (_, query, _) in enumerate(turns):
                lead = (
                    "只改写引号里的那句话，意思不变。只输出一句中文，不回答。\n原句：“那他呢？”\n改写：那他怎么样了？\n原句：“"
                    + query
                    + "”\n改写："
                    if lang == "zh"
                    else 'Paraphrase the sentence without changing its meaning. Output only the paraphrase.\nInput: "How about her?"\nOutput: What about her?\nInput: "'
                    + query
                    + '"\nOutput:'
                )
                yield f"{i}.{lang}.{k}", lead

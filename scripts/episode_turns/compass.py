"""Prospective paired-direction test for the contrastive geometry layer."""

from datetime import date, timedelta
from random import Random

from worlds import FIX as BASE

FIX = BASE.with_name("compass.json")
PAIRS = """化石 编舞 Fossils Choreography
餐车 拼布 Foodtruck Quilt
青瓷 芭蕾 Celadon Ballet
风筝节 造船 Kitefest Boatbuilding
排球 油画 Volleyball Oils
拉花 冰雕 Latte Iceworks
玉米 稻谷 Maize Rice
竹笛 水粉 Bamboo Gouache
夜景 观潮 Skyline Tides
鼓队 书签 Percussion Bookmark
街舞 长跑 HipHop Running
发酵 茶园 Fermentation Teafarm
短片 编程 Shortfilm Coding
定陶 石膏 Ceramics Plaster
讲演 拼接 Speech Collage
游艇 拳击 Yacht Boxing
篝火 荒漠 Bonfire Desert
露天 试镜 Openair Audition
极光 风车 Aurora Windmill
排练厅 配音 Studio Voiceover
村落 灯塔 Village Lighthouse
脚本 漫画 Script Cartoon
转播 印染 Broadcast Dyeing
河豚 贝壳 Puffer Shells""".splitlines()


def scenario(i, lang):
    def tr(c, e):
        return c if lang == "zh" else e

    names = PAIRS[i].split()
    a, b = names[:2] if lang == "zh" else names[2:]
    rng = Random(i + 67011)
    start = date(2017 + i % 8, 1 + i % 8, 14)
    dates = {
        t: sorted(start + timedelta(days=d) for d in rng.sample(range(95), 11))
        for t in (a, b)
    }
    records = [(n, d, str(rng.randrange(10**8))) for n in dates for d in dates[n]]
    rng.shuffle(records)
    pa, pb = rng.sample(range(3, 8), 2)

    def witness(name, index):
        return [name, dates[name][index].isoformat()]

    def step(d):
        return (
            tr(
                "能不能给我看紧邻的较早那条？",
                "Show the neighboring entry on the earlier side?",
            )
            if d == -1
            else tr(
                "我想看紧接着的较晚那条。",
                "Show me the adjacent entry on the later side.",
            )
        )

    da = 1 if i % 2 else -1
    db = -da
    ca, cb = pa + da, pb + db
    toward = rng.choice([-1, 1])
    diff = abs((dates[b][cb] - dates[b][cb + toward]).days)
    adjacent = tr("下一", "next") if toward > 0 else tr("上一", "previous")
    return records, [
        (
            "open",
            tr(f"#{a} 在 {dates[a][pa]}", f"#{a} on {dates[a][pa]}"),
            witness(a, pa),
        ),
        ("step", step(da), witness(a, ca)),
        (
            "weekday",
            tr("那次赶上的是一周的哪一天？", "Which day of the week did that fall on?"),
            dates[a][ca].isoweekday(),
        ),
        (
            "switch",
            tr(f"#{b} 在 {dates[b][pb]}", f"#{b} on {dates[b][pb]}"),
            witness(b, pb),
        ),
        ("step", step(db), witness(b, cb)),
        (
            "gap",
            tr(
                f"这跟{adjacent}次差了几天？",
                f"How many days separate it from the {adjacent} entry?",
            ),
            diff,
        ),
        (
            "resume",
            tr(
                f"咱们接着说之前提的#{a}。",
                f"Let's pick up where we left off with #{a}.",
            ),
            witness(a, ca),
        ),
        (
            "step",
            tr("往前挪一个位置。", "Go back one position.")
            if da == 1
            else tr("往后挪一个位置。", "Go forward one position."),
            witness(a, pa),
        ),
        (
            "aside",
            tr(
                "换个话题，我通常说什么语言？",
                "Changing the subject, which language do I usually speak?",
            ),
            None,
        ),
        ("orphan", step(db), None),
    ]


def prompts():
    for i in range(len(PAIRS)):
        for lang in ("zh", "en"):
            _, turns = scenario(i, lang)
            for j, (_, query, _) in enumerate(turns):
                if j in (0, 3):
                    continue
                lead = (
                    "把原句换成一句自然的口语，保留原意，不添加信息。只给改写。\n原句：我和朋友在哪里碰面？\n改写：我跟朋友在哪儿见呀？\n原句："
                    + query
                    + "\n改写："
                    if lang == "zh"
                    else "Paraphrase conversationally without adding facts. Just the equivalent sentence.\nOriginal: Where do I meet my friend?\nParaphrase: Where am I meeting my friend again?\nOriginal: "
                    + query
                    + "\nParaphrase:"
                )
                yield f"{i}.{lang}.{j}", lead

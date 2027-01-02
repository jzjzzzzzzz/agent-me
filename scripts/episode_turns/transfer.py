"""External control. An unedited, previously unused Microsoft day span is turn two."""

import hashlib
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

from score import DIGEST, replay

PINS = {
    "Chinese": "613d7140b5e677dc943e797aa7287e63fef75ff9b78b38a4a754373c05c9ec3b",
    "English": "7a9ff209927f3c5d9b26e28935706b46ff8433bde4b49e2135dee186752938a4",
}


def read(path, expected):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Wrong revision")
    return json.loads(data.decode("utf-8-sig"))


def spans(folder, lang):
    old = set()
    for x in read(folder / f"{lang}.json", DIGEST[lang]):
        old.add(x["Input"].casefold().strip())
        old.update(r["Text"].casefold().strip() for r in x["Results"])
    seen = set()
    for x in read(folder / "extra" / f"{lang}.json", PINS[lang]):
        if len(x["Results"]) != 1:
            continue
        r = x["Results"][0]
        if r.get("TypeName") != "datetimeV2.date":
            continue
        v = r["Resolution"]["values"]
        if len(v) != 1 or not v[0].get("value"):
            continue
        today = datetime.fromisoformat(x["Context"]["ReferenceDateTime"]).date()
        if v[0]["value"] == "not resolved":
            continue  # No target day to compare.
        day = date.fromisoformat(v[0]["value"])
        q = r["Text"]
        key = q.casefold().strip()
        if day > today or key in old or (today, key) in seen:
            continue
        seen.add((today, key))
        yield q, today, day


def evaluate(folder, mode):
    for lang in PINS:
        hits = 0
        n = 0
        for q, today, day in spans(folder, lang):
            # Both subjects have identical dates. No gold hint in the first turn.
            dates = sorted(
                {today - timedelta(days=i) for i in (0, 1, 2, 3, 8, 13, 30, 91, 366)}
                | {day}
            )
            names = ("花期", "蜜源") if lang == "Chinese" else ("Blossom", "Nectar")
            rows = [
                (t, d, f"code{j * 2 + i}")
                for j, d in enumerate(dates)
                for i, t in enumerate(names)
            ]
            for name in names:
                _, (paths, _) = replay(
                    rows,
                    [f"#{name} {today}", q],
                    "zh" if lang == "Chinese" else "en",
                    mode,
                    as_of=f"{today}T23:59:59Z",
                )
                hits += int(paths[:1] == [[name, str(day)]])
                n += 1
        print(mode, lang, hits, n, "trials", n // 2, "distinct span-clock pairs")


if __name__ == "__main__":
    evaluate(Path(sys.argv[1]), sys.argv[2])

"""Roll out real reviewed stores without teacher forcing. Grade only serialized outputs."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

from worlds import PAIRS, ROOT, SURFACES, world

PINS = {
    "Chinese": "bd72c5f0d16aad00be87cb3fd6730a0b319a35273a272d3bdcfedfeff7c6876c",
    "English": "90070ab8a903ed604e1894a65a56a69353728aa8fff7baa088e5997193bdea85",
}
DIGEST = "b7f677fb7d04438ad8d42b11c92e865b163bf453b928744a788494da1c1422b7"
NAV = ("step", "resume", "jump")
MATH = ("weekday", "gap", "compound")


def load(path, expected):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Holdout changed")
    return data.decode("utf-8-sig")


def predict(records, texts, lang, mode):
    from app.memory import Store
    from app.memory_models import Entry
    from app.twin_atlas import AtlasRequest, build

    with TemporaryDirectory() as root:
        db = Store(Path(root))
        ids = {}
        for topic, stamp, value in records:
            row = db.add(
                Entry(
                    kind="event",
                    key="event.log." + value,
                    content=f"#{topic} · {value}",
                    occurred_at=stamp.isoformat() + "T12:00:00Z",
                )
            )
            version = db.confirm(row["id"], [], 1)
            ids[f"memory/{row['id']}@{version['revision']}"] = [
                topic,
                stamp.isoformat(),
            ]
        trail = []
        for text in texts:
            fields = {"language": lang, "question": text, "trail": trail}
            if mode == "pr261":
                result = build(db, AtlasRequest(**fields))
            else:
                result = build(
                    db,
                    AtlasRequest(**fields, manifold=mode != "off"),
                    flat_ablation=mode == "flat",
                )
            trail = [m.model_dump() for m in result.trail]
            r = result.resolution
            yield {
                "sources": [ids[src.path] for src in result.archive],
                "kind": r.kind if r else None,
                "number": r.number if r else None,
                "learned": getattr(r, "learned", None),
            }


def rollout(mode):
    inputs = json.loads(load(SURFACES, DIGEST))
    data = {}
    for i in range(len(PAIRS)):
        for lang in ("zh", "en"):
            rows, turns = world(i, lang)
            keys = [f"{i}.{lang}.{j}" for j in range(len(turns))]
            data.update(
                zip(
                    keys,
                    predict(rows, [inputs[k] for k in keys], lang, mode),
                    strict=True,
                )
            )
    return data


def normalize(text):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text).casefold())


def exposed():
    phrases = set()
    for row in Path(__file__).with_name("teach.tsv").read_text("utf-8").splitlines():
        phrases.update(normalize(t) for t in row.split("\t")[2:])
    for path in (ROOT / "course/fixtures/episode_turns").glob("*.json"):
        phrases.update(
            normalize(t) for t in json.loads(path.read_text("utf-8")).values()
        )
    return phrases


def score(data):
    known = exposed()
    surfaces = json.loads(load(SURFACES, DIGEST))
    groups = defaultdict(dict)
    for i in range(len(PAIRS)):
        for lang in ("zh", "en"):
            _, turns = world(i, lang)
            complete = True
            for j, (op, _, expected, value) in enumerate(turns):
                key = f"{i}.{lang}.{j}"
                pred = data[key]
                paths = pred["sources"]
                if op in MATH:
                    kind = "gap" if op == "gap" else "weekday"
                    ok = (
                        pred["number"] == value
                        and pred["kind"] == kind
                        and paths == expected
                    )
                    group = "time"
                elif op in ("aside", "orphan"):
                    ok = not paths
                    group = "control"
                else:
                    ok = paths[:1] == expected
                    group = "nav" if op in NAV else "opening"
                groups[op][key] = groups[group][key] = groups[group + "_" + lang][
                    key
                ] = ok
                groups["all"][key] = ok
                if normalize(surfaces[key]) not in known:
                    groups["fresh_" + group][key] = ok
                complete &= ok
            groups["chains"][f"{i}.{lang}"] = complete
    return groups


def compare(old, new):
    fixed = sum(new[k] and not old[k] for k in old)
    lost = sum(old[k] and not new[k] for k in old)
    diffs = [0] * len(PAIRS)
    counts = [0] * len(PAIRS)
    for k, success in old.items():
        i = int(k.split(".")[0])
        diffs[i] += new[k] - success
        counts[i] += 1
    rng = Random(45301)
    values = []
    for _ in range(5000):
        sample = rng.choices(range(len(PAIRS)), k=len(PAIRS))
        denom = sum(counts[i] for i in sample)
        if denom:
            values.append(100 * sum(diffs[i] for i in sample) / denom)
    values.sort()
    return {
        "pp": round(100 * (fixed - lost) / len(old), 2),
        "interval": [
            round(values[int((len(values) - 1) * f)], 2) for f in (0.025, 0.975)
        ],
        "fixed": fixed,
        "lost": lost,
    }


def report(folder):
    runs = {
        m: score(json.loads((folder / (m + ".json")).read_text()))
        for m in ("pr261", "off", "flat", "factor")
    }
    return {
        "scores": {
            m: {g: [sum(x.values()), len(x)] for g, x in result.items()}
            for m, result in runs.items()
        },
        "differences": {
            m: {
                g: compare(runs[m][g], runs["factor"][g])
                for g in (
                    "nav",
                    "time",
                    "compound",
                    "chains",
                    "fresh_nav",
                    "fresh_time",
                )
            }
            for m in ("pr261", "flat")
        },
    }


def corpus(folder, lang):
    import io

    from app.temporal_metric import operands

    raw = load(folder / (lang + ".csv"), PINS[lang])
    for i, row in enumerate(csv.DictReader(io.StringIO(raw))):
        if row["date_format"] == "ISO" and row["Task"] == "Date_arithmetic":
            text = row["Question"]
            if operands(text):
                yield str(i), text, row["Answer"].strip()


def calendar_outputs(folder):
    from app.temporal_metric import calculate

    out = {}
    for lang in PINS:
        out[lang] = {}
        for key, text, _ in corpus(folder, lang):
            values = {}
            for method in ("flat", "factor"):
                result = calculate(text, flat=method == "flat")
                values[method] = str(result.end) if result else None
            out[lang][key] = values
    return out


def calendar_score(folder, predictions):
    from app.episode_dates import shift
    from app.temporal_metric import UNITS, operands

    result = {}
    for lang in PINS:
        hits = defaultdict(int)
        for key, text, target in corpus(folder, lang):
            hits["n"] += 1
            stamp, count, _ = operands(text)
            possible = set()
            for unit in UNITS[:-1]:
                for sign in (-1, 1):
                    try:
                        possible.add(str(shift(stamp, sign * count, unit)))
                    except (ValueError, OverflowError):
                        pass
            hits["possible"] += target in possible
            hits["iso"] += bool(re.fullmatch(r"\d{4}-\d\d-\d\d", target))
            guesses = predictions[lang][key]
            for name, p in guesses.items():
                hits[name] += p == target
                hits[name + "_abstain"] += p is None
            hits["fixed"] += guesses["flat"] != target == guesses["factor"]
            hits["lost"] += guesses["flat"] == target != guesses["factor"]
        result[lang] = dict(hits)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=["pr261", "off", "factor", "flat", "report", "dates", "date_score"],
    )
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    if args.action == "report":
        output = report(args.folder)
    elif args.action == "dates":
        output = calendar_outputs(args.folder)
    elif args.action == "date_score":
        output = calendar_score(
            args.folder, json.loads((args.folder / "dates.json").read_text())
        )
    else:
        output = rollout(args.action)
    print(json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True))

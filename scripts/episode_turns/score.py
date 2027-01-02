"""Compare exact backend trees via PYTHONPATH. The model only sees text and reviewed rows."""

import argparse
import hashlib
import json
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from random import Random
from statistics import mean
from tempfile import TemporaryDirectory

from worlds import FIX, PAIRS, scenario

DIGEST = {
    "Chinese": "f8b69a089a374a87680553a7bf912342e5b337ecc04b1b27e4afead03a031f17",
    "English": "fe9c4828e187eea81e868d03faf1896afabb792f435364f4e27c4a12e827f688",
}


def calendar(folder):
    from app.episode_dates import resolve_day

    for lang, expected in DIGEST.items():
        raw = (folder / f"{lang}.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("Changed source")
        trials = {}
        for item in json.loads(raw.decode("utf-8-sig")):
            if len(item["Results"]) != 1:
                continue
            value = item["Results"][0]["Value"]
            gold = value["PastResolution"]
            if gold != value["FutureResolution"] or not gold.get("date"):
                continue
            anchor = datetime.fromisoformat(item["Context"]["ReferenceDateTime"]).date()
            key = item["Input"], anchor
            trials[key] = date.fromisoformat(gold["date"])
        preds = [(resolve_day(q, d), truth) for (q, d), truth in trials.items()]
        print(
            lang,
            {
                "n": len(trials),
                "correct": sum(p == t for p, t in preds),
                "abstained": sum(p is None for p, t in preds),
            },
        )


def replay(records, questions, lang, mode, *, as_of=None):
    from app.memory import Store
    from app.memory_models import Entry
    from app.personal_agent import PersonalAgent
    from app.retrieval import AskRequest, PersonalRetriever

    with TemporaryDirectory() as folder:
        store = Store(Path(folder))
        index = {}
        for name, day, token in records:
            row = store.add(
                Entry(
                    kind="event",
                    key="journal.event." + token,
                    occurred_at=day.isoformat() + "T12:00:00Z",
                    content=f"#{name} · {token}",
                )
            )
            confirmed = store.confirm(row["id"], [], 1)
            index[f"memory/{row['id']}@{confirmed['revision']}"] = [
                name,
                day.isoformat(),
            ]
        if len(index) != len(records):
            raise ValueError("Duplicate record")
        agent = PersonalAgent(PersonalRetriever(store, unbound_is_owner=True))
        trail = ()
        last = ""
        for q in questions:
            value = None
            if mode == "personal":
                out = agent.ask(AskRequest(question=q, locale=lang))
                paths = [e.path for e in out.evidence if e.purpose == "answer"]
            else:
                from app.twin_atlas import AtlasRequest, build

                kwargs = {"as_of": as_of}
                if mode == "carry":
                    names = {n for n, _, _ in records if n.casefold() in q.casefold()}
                    if len(names) == 1:
                        last = names.pop()
                    elif last:
                        q = f"#{last} " + q
                if mode in ("thread", "one", "on", "off"):
                    kwargs["trail"] = trail[:1] if mode == "one" else trail
                if mode in ("on", "off"):
                    kwargs["compass"] = mode == "on"
                out = build(store, AtlasRequest(question=q, language=lang, **kwargs))
                paths = [e.path for e in out.archive]
                if mode in ("thread", "one", "solo", "on", "off"):
                    trail = out.trail
                    if out.resolution:
                        value = [out.resolution.kind, out.resolution.number]
            yield [[index[p] for p in dict.fromkeys(paths)], value]


def run(mode, items):
    results = {}
    for i in range(len(PAIRS)):
        for lang in ("zh", "en"):
            records, turns = scenario(i, lang)
            keys = [f"{i}.{lang}.{j}" for j in range(len(turns))]
            for key, result in zip(
                keys, replay(records, [items[k] for k in keys], lang, mode), strict=True
            ):
                results[key] = result
    return results


def score(preds):
    scores = defaultdict(dict)
    for i in range(len(PAIRS)):
        for lang in ("zh", "en"):
            records, turns = scenario(i, lang)
            for j, (op, _, truth) in enumerate(turns):
                key = f"{i}.{lang}.{j}"
                paths, value = preds[key]
                if op in ("absent", "orphan", "aside"):
                    success = not paths
                elif op == "weekday":
                    success = value == ["weekday", truth] and paths[:1] == [
                        turns[j - 1][-1]
                    ]
                elif op == "gap":
                    name, d = turns[j - 1][-1]
                    direction = (
                        1 if "next" in turns[j][1] or "下一" in turns[j][1] else -1
                    )
                    series = sorted(
                        day.isoformat() for n, day, _ in records if n == name
                    )
                    other = series[series.index(d) + direction]
                    success = value == ["gap", truth] and paths[:2] == [
                        [name, d],
                        [name, other],
                    ]
                else:
                    success = paths[:1] == [truth]
                    scores["top1"][key] = success
                    if op in ("step", "resume", "jump"):
                        scores["context"][key] = success
                        scores["context_" + lang][key] = success
                if op in ("gap", "weekday"):
                    scores["math_" + lang][key] = success
                if op == "resume":
                    scores["resume_even" if i % 2 == 0 else "resume_odd"][key] = success
                scores["all"][key] = scores[op][key] = success
                scores[lang][key] = success
            scores["complete"][f"{i}.{lang}"] = all(
                scores["all"][f"{i}.{lang}.{j}"] for j in range(len(turns))
            )
    return scores


def compare(files):
    rows = {p.stem: score(json.loads(p.read_text())) for p in files}
    for method, groups in rows.items():
        print(
            method,
            {
                g: f"{sum(records.values())}/{len(records)}"
                for g, records in groups.items()
            },
        )
    if "thread" not in rows:
        return
    for group in ("context", "top1", "all"):
        new = rows["thread"][group]
        for method, groups in rows.items():
            if method == "thread":
                continue
            old = groups[group]
            # Both languages and all turns of a world stay in one paired bootstrap unit.
            deltas = [
                mean(new[k] - old[k] for k in new if k.startswith(f"{i}."))
                for i in range(len(PAIRS))
            ]
            rng = Random(3041)
            bounds = sorted(
                mean(rng.choices(deltas, k=len(deltas))) for _ in range(4000)
            )
            print(
                "thread minus",
                method,
                group,
                [round(x * 100, 1) for x in [mean(deltas), bounds[99], bounds[3899]]],
                "fixed",
                sum(new[k] and not old[k] for k in new),
                "harmed",
                sum(old[k] and not new[k] for k in new),
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "mode",
        choices=(
            "thread",
            "one",
            "on",
            "off",
            "solo",
            "personal",
            "atlas",
            "carry",
            "dates",
            "report",
        ),
    )
    parser.add_argument("paths", nargs="*", type=Path)
    parser.add_argument(
        "--seed", action="store_true", help="Development wording instead of blind draw"
    )
    parser.add_argument("--replication", action="store_true")
    parser.add_argument("--interruptions", action="store_true")
    parser.add_argument("--compass", action="store_true")
    args = parser.parse_args()
    if args.compass:
        from compass import FIX, PAIRS, scenario
    elif args.interruptions:
        from interruptions import FIX, PAIRS, scenario
    elif args.replication:
        from replication import FIX, PAIRS, scenario
    if args.mode == "report":
        compare(args.paths)
    elif args.mode == "dates":
        calendar(args.paths[0])
    else:
        if args.seed:
            items = {
                f"{i}.{lang}.{j}": turn[1]
                for i in range(len(PAIRS))
                for lang in ("zh", "en")
                for j, turn in enumerate(scenario(i, lang)[1])
            }
        else:
            items = json.loads(FIX.read_text())
        print(json.dumps(run(args.mode, items), ensure_ascii=False))

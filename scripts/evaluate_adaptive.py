"""Agent-Me Adaptive Memory Benchmark: isolated, synthetic, no environment or model."""

from __future__ import annotations

import csv
import json
import math
import random
import re
import sys
from argparse import ArgumentParser
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from statistics import mean, median
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.adaptive import Experiment, HistoryRun
from app.decisions import Compare, Historical, Recorded, gated_rank
from app.equivalence import EquivalenceManager
from app.hybrid import HybridIndex
from app.identity import IdentityStore
from app.memory import Entry, Store
from app.memory_models import EntityInput
from app.owner_models import EquivalencePolicy
from app.proactive import Event, ExecutionPolicy, Inbox, recommend
from app.retrieval import AskRequest, PersonalRetriever

FIXTURE = ROOT / "course/fixtures/adaptive/holdout.json"
SEED = 73
K = 3
MODES = {
    "none": ("never", Experiment()),
    "always": ("always", Experiment()),
    "existing": ("existing", Experiment()),
    "adaptive": ("adaptive", Experiment(temporal=False)),
    "temporal": ("adaptive", Experiment()),
    "learned": ("learned", Experiment()),
    "no_hybrid": ("adaptive", Experiment(hybrid=False)),
    "no_post": ("adaptive", Experiment(utility=False)),
    "no_threshold": ("adaptive", Experiment(threshold=0)),
    "no_consolidation": ("adaptive", Experiment(consolidate=False)),
}


def ratio(n, d):
    return n / d if d else None


def average(items):
    values = [x for x in items if x is not None]
    return mean(values) if values else None


def interval(values):
    rng = random.Random(SEED)
    draws = sorted(mean(rng.choices(values, k=len(values))) for _ in range(1000))
    return [draws[24], draws[974]]


def setup(store, fixture):
    ids = {}
    projects = {}
    identity = IdentityStore(store)
    for label, raw in fixture["records"].items():
        raw = dict(raw)
        project = raw.pop("project", None)
        if project and project not in projects:
            entity = identity.add(EntityInput(kind="project", name=project))
            identity.confirm(entity["id"], 1)
            projects[project] = entity["id"]
        item = store.add(Entry(**raw, entity_id=projects.get(project)))
        store.confirm(item["id"], [])
        ids[item["id"]] = label
    EquivalenceManager(store).configure(
        EquivalencePolicy(groups=[{"terms": ["乐器", "instrument"]}]), 1
    )
    return ids, projects


def ranks(ranked, relevant):
    if not relevant:
        return {"precision_at_k": None, "recall_at_k": None, "mrr": None, "ndcg": None}
    hit = [i for i, name in enumerate(ranked[:K]) if name in relevant]

    def gain(i):
        return 1 / math.log2(i + 2)

    return {
        "precision_at_k": len(hit) / K,
        "recall_at_k": len(hit) / len(relevant),
        "mrr": 1 / (hit[0] + 1) if hit else 0,
        "ndcg": sum(map(gain, hit)) / sum(map(gain, range(min(K, len(relevant))))),
    }


def measure(store, fixture, ids, projects, case, policy, config):
    label, q, opts, need, relevant, expected = case
    opts = dict(opts)
    project = opts.pop("project", None)
    req = AskRequest(
        question=q,
        entity_id=projects.get(project),
        as_of=opts.pop("as_of", None),
        history={"policy": policy, **opts},
        include_documents=False,
        limit=K,
    )
    start = perf_counter()
    run = HistoryRun(PersonalRetriever(store), req, config)
    answer = run.answer(req)
    latency = (perf_counter() - start) * 1000
    trace = answer.history_trace

    def labels(paths):
        return list(
            dict.fromkeys(
                ids.get(x.split("/")[-1].split("@")[0], "other") for x in paths
            )
        )

    ranked = labels(run.ranked)
    selected = labels([x.path for x in answer.evidence if x.purpose == "answer"])
    # Score the actual answer independently of the top-K candidate list.
    texts = {k: r["content"] for k, r in fixture["records"].items()}
    leaked = "SecretRaga" in answer.model_dump_json()
    cited = {k for k, v in texts.items() if v in answer.answer}
    abstain = not answer.claims and answer.status in ("unknown", "outdated", "disputed")
    correct = {
        "answer": set(relevant) == cited and answer.status == "known",
        "clarify": answer.status == "ambiguous" and not cited,
        "instruction": opts.get("instruction", q) in answer.answer and not cited,
        "abstain": abstain and not cited,
    }[expected]

    def tokens(text):
        return len(re.findall(r"[\u3400-\u9fff]|[a-zA-Z0-9_]+|[^\w\s]", text))

    return dict(
        case=label,
        need=need,
        retrieve=trace.retrieved,
        score=trace.score,
        ranked=ranked[:K],
        selected=selected,
        utility=int(correct and not leaked),
        over=int(bool(set(selected) - set(relevant))),
        privacy=int(leaked),
        stale=int(bool({"expired", "old"} & (set(selected) - set(relevant)))),
        abstained=int(abstain) if expected == "abstain" else None,
        tokens_proxy=tokens(q)
        + tokens(answer.answer)
        + sum(tokens(e.value) for e in answer.evidence),
        provider_tokens=0,
        retrieval_ms=trace.retrieval_ms,
        end_to_end_ms=latency,
        **ranks(ranked, relevant),
    )


def metrics(rows):
    n = len(rows)
    tp = sum(x["need"] and x["retrieve"] for x in rows)
    need = sum(x["need"] for x in rows)
    retrieved = sum(x["retrieve"] for x in rows)
    calibration = 0
    for i in range(5):
        group = [x for x in rows if min(4, int(x["score"] * 5)) == i]
        if group:
            calibration += abs(sum(x["score"] - x["need"] for x in group)) / n
    return dict(
        gate_precision=ratio(tp, retrieved),
        gate_recall=ratio(tp, need),
        gate_f1=ratio(2 * tp, need + retrieved),
        unnecessary_rate=ratio(retrieved - tp, n - need),
        missed_rate=ratio(need - tp, need),
        gate_ece=calibration,
        preference_accuracy=average(
            x["utility"] for x in rows if x["case"][0] in "FGHI"
        ),
        temporal_consistency=average(
            x["utility"] for x in rows if x["case"][0] in "EGH"
        ),
        utility_ci95=interval([x["utility"] for x in rows]),
        **{
            k: average(x[k] for x in rows)
            for k in (
                "precision_at_k",
                "recall_at_k",
                "mrr",
                "ndcg",
                "utility",
                "over",
                "stale",
                "abstained",
                "privacy",
                "tokens_proxy",
                "provider_tokens",
                "retrieval_ms",
                "end_to_end_ms",
            )
        },
    )


def decisions():
    data = json.loads(FIXTURE.with_name("choices.json").read_text(encoding="utf8"))
    split = datetime(2025, 6, 1, tzinfo=UTC)
    past = []
    for i, (context, alts, selected, constraints, why, outcome) in enumerate(
        data["past"]
    ):
        at = split - timedelta(days=70 - 3 * i)
        choice = Recorded(
            context=context,
            alternatives=alts,
            selected=selected,
            constraints=constraints,
            rationale=why,
            timestamp=at,
            outcome=outcome,
            feedback_at=at + timedelta(days=1),
        )
        past.append(
            Historical(
                id=f"obs-{i}",
                revision=2,
                observed_at=at + timedelta(days=2),
                decision=choice,
                rejected=[x for x in alts if x != selected],
            )
        )
    table = {}
    for method in (
        "no_decisions",
        "random",
        "frequency",
        "nearest",
        "weighted",
        "pairwise",
    ):
        predictions = []
        correct = []
        abstentions = []
        for i, (context, alts, constraints, target) in enumerate(data["held_out"]):
            query = Compare(
                context=context,
                alternatives=alts,
                constraints=constraints,
                before=split + timedelta(days=i),
                method=method if method != "no_decisions" else "weighted",
                use_memory=method != "no_decisions",
                seed=SEED + i,
            )
            result = gated_rank(query, lambda: past)
            predicted = result.ranking[0] if result.ranking else None
            predictions.append(predicted)
            if target is None:
                abstentions.append(int(predicted is None))
            else:
                correct.append(int(predicted == target))
        table[method] = {
            "n": len(correct),
            "ranking_accuracy": mean(correct),
            "ci95": interval(correct),
            "abstention": mean(abstentions),
            "predictions": predictions,
        }
    return table


def interventions(fixture):
    now = datetime(2025, 1, 1, 12, tzinfo=UTC)
    state = Inbox(policy=ExecutionPolicy(enabled=True))
    checks = []
    for key, kind, hours, expected in fixture["interventions"]:
        event = Event(trigger=kind, reference=key, revision=1, hours=hours)
        checks.append(
            {
                "case": key,
                "expected": expected,
                "delivered": bool(recommend([event], state, now)),
            }
        )
    return checks


def snapshot(report):
    keys = ("gate_f1", "recall_at_k", "utility", "privacy")
    return {
        "fixture": report["fixture"],
        "size": len(report["results"]["none"]["cases"]),
        "rows": [
            {"mode": mode, **{k: result["metrics"][k] for k in keys}}
            for mode, result in report["results"].items()
        ],
        "choices": {k: x["ranking_accuracy"] for k, x in report["choices"].items()},
    }


def performance(store):
    # Exercise the same ephemeral index as the draft/verification path.
    docs = {str(i): (1, f"project sample {i} local planning notes") for i in range(256)}
    index = HybridIndex()

    def run():
        start = perf_counter()
        index.rank("planning", docs, store, hybrid=True, exact=False)
        return (perf_counter() - start) * 1000

    cold = run()
    warm = [run() for _ in range(10)]
    if index.updated:
        raise RuntimeError("Unchanged records were re-encoded")
    docs["2"] = (2, "changed")
    del docs["3"]
    changed = run()
    if index.updated != 1 or "3" in index.rows:
        raise RuntimeError("Invalidation regression")
    return {
        "documents": 256,
        "cold_ms": cold,
        "warm_median_ms": median(warm),
        "warm_runs": len(warm),
        "one_change_one_removal_ms": changed,
        "changed_encodings": index.updated,
    }


class FixtureClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 6, 1, 12, tzinfo=UTC).astimezone(tz)


def evaluate():
    # v2 breaks equal-score ties by identifier. Scope deterministic IDs and time
    # to the isolated runner only, never the application or the owner's database.
    rng = random.Random(SEED)

    def identity():
        return UUID(int=rng.getrandbits(128), version=4)

    with (
        patch("app.memory.uuid4", identity),
        patch("app.identity.uuid4", identity),
        patch("app.memory.datetime", FixtureClock),
        patch("app.identity.datetime", FixtureClock),
        patch("app.retrieval.datetime", FixtureClock),
    ):
        return run_fixture()


def run_fixture():
    fixture = json.loads(FIXTURE.read_text(encoding="utf8"))
    cases = fixture["cases"]
    if len({x[0] for x in cases}) != len(cases):
        raise ValueError("Duplicate case ID")
    results = {}
    with TemporaryDirectory() as folder:
        store = Store(folder)
        ids, projects = setup(store, fixture)
        perf = performance(store)
        for name, (policy, config) in MODES.items():
            rows = [
                measure(store, fixture, ids, projects, c, policy, config) for c in cases
            ]
            results[name] = {
                "metrics": metrics(rows),
                "cases": rows,
                "config": {"policy": policy, **asdict(config)},
            }
    return {
        "performance": perf,
        "choices": decisions(),
        "decision_experiment": {
            "split": "2025-06-01T00:00:00Z",
            "past": 6,
            "answerable": 6,
            "insufficient": 1,
            "temporal_adaptive": "no_decisions",
            "temporal_adaptive_with_decisions": "weighted",
        },
        "interventions": interventions(fixture),
        "fixture": sha256(
            FIXTURE.read_bytes() + FIXTURE.with_name("choices.json").read_bytes()
        ).hexdigest(),
        "seed": SEED,
        "clock": FixtureClock.now(UTC).isoformat(),
        "k": K,
        "synthetic": True,
        "version": fixture["version"],
        "results": results,
    }


def main():
    parser = ArgumentParser()
    parser.add_argument("--out", type=Path)
    parser.add_argument("--snapshot", action="store_true")
    args = parser.parse_args()
    report = evaluate()
    if args.snapshot:
        path = ROOT / "backend/tests/fixtures/adaptiveResults.json"
        path.write_text(
            json.dumps(snapshot(report), indent=2, ensure_ascii=False) + "\n",
            encoding="utf8",
        )
    elif snapshot(report) != json.loads(
        (ROOT / "backend/tests/fixtures/adaptiveResults.json").read_text("utf8")
    ):
        raise SystemExit(
            "Stale snapshot: inspect results before regenerating --snapshot"
        )
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "adaptive.json").write_text(
            json.dumps(report, indent=2), encoding="utf8"
        )
        with (args.out / "adaptive.csv").open(
            "w", encoding="utf8", newline=""
        ) as stream:
            writer = csv.DictWriter(
                stream, fieldnames=["mode", *report["results"]["none"]["metrics"]]
            )
            writer.writeheader()
            for mode, data in report["results"].items():
                writer.writerow({"mode": mode, **data["metrics"]})
        with (args.out / "choices.csv").open(
            "w", encoding="utf8", newline=""
        ) as stream:
            writer = csv.DictWriter(
                stream, fieldnames=["method", *report["choices"]["weighted"]]
            )
            writer.writeheader()
            for method, row in report["choices"].items():
                writer.writerow({"method": method, **row})
    for name, data in report["results"].items():
        print(
            name,
            {
                k: round(data["metrics"][k], 4)
                for k in ("gate_f1", "utility", "privacy", "stale")
            },
        )
    if any(x["expected"] != x["delivered"] for x in report["interventions"]):
        raise SystemExit("Intervention regression")
    if any(d["metrics"]["privacy"] for d in report["results"].values()):
        raise SystemExit("Privacy regression")
    if report["results"]["temporal"]["metrics"]["stale"]:
        raise SystemExit("Stale evidence")


if __name__ == "__main__":
    main()

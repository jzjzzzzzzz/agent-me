"""Optional offline dataset adapters. No downloading, scoring or production store."""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

DATASETS = ("longmemeval", "locomo", "personamem", "personamem-v3", "horizonbench")


@dataclass(frozen=True)
class Sample:
    uid: str
    kind: str
    inputs: dict
    labels: dict


def text(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected nonempty string")
    return value


def sequence(value: object) -> list:
    if not isinstance(value, list):
        raise TypeError("Expected an array")
    return value


def adapt(dataset: str, row: dict) -> Iterator[Sample]:
    """Decode one authorized JSON object. Ground truth is never part of inputs."""
    if dataset == "longmemeval":
        ids = sequence(row["haystack_session_ids"])
        sessions = sequence(row["haystack_sessions"])
        # Session answers may be flagged with has_answer. Whitelist turn fields.
        context = {
            text(key): [
                {"role": text(turn["role"]), "content": text(turn["content"])}
                for turn in sequence(turns)
            ]
            for key, turns in zip(ids, sessions, strict=True)
        }
        if len(context) != len(ids):
            raise ValueError("Duplicate session")
        yield Sample(
            text(row["question_id"]),
            "qa",
            {
                "question": text(row["question"]),
                "sessions": context,
                "question_date": row.get("question_date"),
                "dates": row.get("haystack_dates"),
            },
            {"answer": row["answer"], "evidence": sequence(row["answer_session_ids"])},
        )
    elif dataset == "locomo":
        context = {
            key: [
                {
                    "speaker": text(turn["speaker"]),
                    "text": text(turn["text"]),
                    "id": text(turn["dia_id"]),
                }
                for turn in sequence(value)
            ]
            for key, value in row["conversation"].items()
            if re.fullmatch(r"session_\d+", key)
        }
        if not context:
            raise ValueError("Expected conversation sessions")
        for i, q in enumerate(sequence(row["qa"])):
            if "answer" not in q:
                continue  # Never use an adversarial distractor as truth.
            yield Sample(
                f"{row['sample_id']}:{i}",
                "qa",
                {"question": text(q["question"]), "sessions": context},
                {
                    "answer": q["answer"],
                    "evidence": sequence(q["evidence"]),
                    "category": q["category"],
                },
            )
    elif dataset == "personamem":
        # Retain a pointer, NOT a future-inclusive join to the shared transcript.
        end = row["end_index_in_shared_context"]
        if type(end) is not int or end < 0:
            raise ValueError("Expected context cutoff")
        yield Sample(
            text(row["question_id"]),
            "question_reference",
            {
                "question": text(row["user_question_or_message"]),
                "options": text(row["all_options"]),
                "context": text(row["shared_context_id"]),
                "end": end,
            },
            {"answer": text(row["correct_answer"])},
        )
    elif dataset == "personamem-v3":
        if type(row["timestamp"]) is not int:
            raise ValueError("Expected event timestamp")
        yield Sample(
            f"{row['persona_id']}:{text(row['event_id'])}",
            "event",
            {"time": row["timestamp"], "summary": text(row["event_summary"])},
            {},
        )
    elif dataset == "horizonbench":
        items = sequence(json.loads(text(row["options"])))
        options = {text(x["letter"]): text(x["option"]) for x in items}
        if (
            len(items) != 5
            or set(options) != set("ABCDE")
            or row["correct_letter"] not in options
        ):
            raise ValueError("Invalid multiple choice row")
        yield Sample(
            str(row["id"]),
            "prompt",
            {"prompt": text(row["conversation"]), "options": options},
            {"answer": row["correct_letter"]},
        )
    else:
        raise ValueError("Unknown dataset")


def inspect(dataset: str, path: Path, *, authorized: bool = False) -> dict:
    if authorized is not True:
        raise PermissionError("Confirm dataset authorization before reading")
    counts = Counter()
    seen = set()
    with path.open(encoding="utf-8") as rows:
        for number, line in enumerate(rows, 1):
            try:
                for sample in adapt(dataset, json.loads(line)):
                    if sample.uid in seen:
                        raise ValueError("Duplicate ID")
                    seen.add(sample.uid)
                    counts[sample.kind] += 1
            except (KeyError, ValueError, TypeError, AttributeError):
                raise ValueError(f"Invalid {dataset} input at line {number}") from None
    return dict(counts)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", choices=DATASETS)
    parser.add_argument("jsonl", type=Path)
    parser.add_argument("--authorized", action="store_true", required=True)
    args = parser.parse_args()
    print(json.dumps(inspect(args.dataset, args.jsonl, authorized=args.authorized)))

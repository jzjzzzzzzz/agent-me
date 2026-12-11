"""Compare exact-word and inflection-aware matching of owner memory on labeled fictional cases.

Every question is asked on both private paths over the same records: chat recall, which
selects memory for private chat, and personal retrieval, which grounds the personal Agent.
Record keys use owner prefixes such as ``profile.`` so first-person questions may use them.
"""

from __future__ import annotations

import argparse
import html
import json
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.knowledge import RECORD_MATCHING, TermMatching
from app.memory import Store
from app.memory_models import Entry
from app.retrieval import PersonalRetriever
from app.retrieval_models import AskRequest

FIXTURE = ROOT / "course" / "fixtures" / "private_matching_cases.json"
PATHS = ("chat", "personal")
CATEGORIES = (
    "literal",
    "inflection",
    "framing",
    "irregular",
    "paraphrase",
    "unsupported",
)
# Word forms cannot connect different words with the same meaning, so these cases are
# measured and reported but never gated. Irregular forms are gated: owner records read a
# list of them (``IRREGULAR_FORMS``).
REPORTED_ONLY = frozenset({"paraphrase"})
# Gated "path:case" outcomes the default still misses, and why. The gate also fails when
# one of these starts to pass, so this list and the documentation stay accurate.
_GO_HIKING = "'go' appears in no record, so 'go hiking' covers half the question"
_PARTIAL = (
    "only 'sourdough' and 'bread' match exactly, and a partial match needs exact words; "
    "folding 'bake' as well would also ground 'Do I plan two-week holidays?'"
)
KNOWN_MISSES: dict[str, str] = {
    "chat:inflection-go-hiking": _GO_HIKING,
    "personal:inflection-go-hiking": _GO_HIKING,
    "chat:inflection-bake-sourdough-weekends": _PARTIAL,
    "personal:inflection-bake-sourdough-weekends": _PARTIAL,
}


def _exact_words(stop_words: str) -> TermMatching:
    return TermMatching(
        fold_inflections=False,
        stop_words=frozenset(stop_words.split()),
        distinctive_support=False,
        heading_context=False,
    )


# The exact-word rules this change replaced, frozen here to measure it: no folding, and
# the framing words each path ignored before it.
BEFORE = {
    "chat": _exact_words(
        "a an and are as at be by can could did do does for from had has have how i in is it "
        "me my of on or please remember s tell that the this to was what when where which who "
        "why will with would you your about"
    ),
    "personal": _exact_words(
        "a an and are as at be by can do does for from had has have how i in is it me my of on "
        "or the this to was what when where which who why will with you your tell about please "
        "know"
    ),
}


@dataclass(frozen=True)
class CaseResult:
    case_id: str
    path: str
    category: str
    relevant: tuple[str, ...]
    before: tuple[str, ...]
    current: tuple[str, ...]
    before_pass: bool
    current_pass: bool
    gated: bool
    known_miss: str | None


def load_cases(path: Path) -> tuple[list[dict[str, str]], list[dict[str, Any]]]:
    """Validate the fixture and return its records with the labeled cases."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError("private matching cases must be a version 1 object")
    records, cases = data.get("records"), data.get("cases")
    if not isinstance(records, list) or not records:
        raise ValueError("private matching cases must contain a non-empty record list")
    if not isinstance(cases, list) or not cases:
        raise ValueError("private matching cases must contain a non-empty case list")
    labels: set[str] = set()
    for index, record in enumerate(records):
        if (
            not isinstance(record, dict)
            or set(record) != {"label", "key", "content"}
            or not all(
                isinstance(value, str) and value.strip() for value in record.values()
            )
        ):
            raise ValueError(f"record {index} has an invalid shape")
        if record["label"] in labels:
            raise ValueError(f"record {index} repeats the label {record['label']}")
        labels.add(record["label"])
    seen: set[str] = set()
    for index, case in enumerate(cases):
        if not isinstance(case, dict) or set(case) != {
            "id",
            "category",
            "question",
            "relevant",
            "basis",
        }:
            raise ValueError(f"case {index} has an invalid shape")
        if not isinstance(case["id"], str) or not case["id"] or case["id"] in seen:
            raise ValueError(f"case {index} has a missing or duplicate ID")
        seen.add(case["id"])
        if case["category"] not in CATEGORIES:
            raise ValueError(f"case {case['id']} has an unknown category")
        if not isinstance(case["question"], str) or not case["question"].strip():
            raise ValueError(f"case {case['id']} has an empty question")
        relevant = case["relevant"]
        if not isinstance(relevant, list) or not set(relevant) <= labels:
            raise ValueError(f"case {case['id']} names a record outside the fixture")
        if (case["category"] == "unsupported") != (not relevant):
            raise ValueError(f"case {case['id']}: only unsupported cases lack records")
        if not isinstance(case["basis"], str) or not case["basis"].strip():
            raise ValueError(f"case {case['id']} must explain its label")
    gated = {
        f"{path}:{case['id']}"
        for case in cases
        if case["category"] not in REPORTED_ONLY
        for path in PATHS
    }
    if not set(KNOWN_MISSES) <= gated:
        raise ValueError(
            f"known misses name no gated case: {sorted(set(KNOWN_MISSES) - gated)}"
        )
    return records, cases


Ask = Callable[[str, str, TermMatching | None], tuple[str, ...]]


@contextmanager
def _workspace(records: list[dict[str, str]]) -> Iterator[Ask]:
    """Seed confirmed records in a temporary workspace and yield a question function.

    The function asks a path and returns the sorted labels of the records it used; a
    ``None`` policy uses the production default. Labels are sorted because records with
    equal scores follow their random IDs, and a case passes on the set alone.
    """
    with TemporaryDirectory(prefix="agent-me-private-matching-") as directory:
        store = Store(directory)
        labels = {}
        for record in records:
            new = store.add(Entry(key=record["key"], content=record["content"]))
            store.confirm(new["id"], [], new["revision"])
            labels[new["id"]] = record["label"]
        retrievers: dict[TermMatching | None, PersonalRetriever] = {}

        def ask(
            path: str, question: str, matching: TermMatching | None
        ) -> tuple[str, ...]:
            if path == "chat":
                recall = (
                    store.chat_recall(question)
                    if matching is None
                    else store.chat_recall(question, matching=matching)
                )
                ids = [
                    m.document.path.removeprefix("memory/")
                    for m in recall.matches
                    if m.score > 0
                ]
            else:
                if matching not in retrievers:
                    retrievers[matching] = (
                        PersonalRetriever(store)
                        if matching is None
                        else PersonalRetriever(store, matching=matching)
                    )
                result = retrievers[matching].retrieve(
                    AskRequest(question=question, include_documents=False)
                )
                ids = [
                    item.path.removeprefix("memory/").split("@")[0]
                    for item in result.evidence
                    if item.kind == "memory_value" and item.purpose == "answer"
                ]
            return tuple(sorted({labels[item_id] for item_id in ids}))

        yield ask


def _passes(relevant: tuple[str, ...], returned: tuple[str, ...]) -> bool:
    """An answerable case needs only relevant records; an unsupported one needs none.

    Both paths hand every returned record to the answer, so one unrelated record fails
    the case even when the relevant record is also returned.
    """
    if not relevant:
        return not returned
    return bool(returned) and set(returned) <= set(relevant)


def evaluate(path: Path = FIXTURE) -> list[CaseResult]:
    records, cases = load_cases(path)
    results = []
    with _workspace(records) as ask:
        for case in cases:
            relevant = tuple(case["relevant"])
            for name in PATHS:
                before = ask(name, case["question"], BEFORE[name])
                current = ask(name, case["question"], None)
                results.append(
                    CaseResult(
                        case_id=case["id"],
                        path=name,
                        category=case["category"],
                        relevant=relevant,
                        before=before,
                        current=current,
                        before_pass=_passes(relevant, before),
                        current_pass=_passes(relevant, current),
                        gated=case["category"] not in REPORTED_ONLY,
                        known_miss=KNOWN_MISSES.get(f"{name}:{case['id']}"),
                    )
                )
    return results


def gate_failures(results: list[CaseResult]) -> list[str]:
    """Return "path:case" for gated cases with an unexpected outcome and lost answers."""
    return [
        f"{result.path}:{result.case_id}"
        for result in results
        if (result.gated and result.current_pass != (result.known_miss is None))
        or (result.before_pass and not result.current_pass)
    ]


def tally(rows: list[tuple[str, bool]]) -> dict[str, Any]:
    """Summarize (category, passed) rows: answers by category and unsupported grounded."""
    by_category: dict[str, list[int]] = {}
    for category, passed in rows:
        counts = by_category.setdefault(category, [0, 0])
        counts[0] += passed
        counts[1] += 1
    answerable = [(c, p) for c, p in rows if c != "unsupported"]
    unsupported = by_category.get("unsupported", [0, 0])
    return {
        "answered": sum(passed for _, passed in answerable),
        "answerable": len(answerable),
        "unsupported_grounded": unsupported[1] - unsupported[0],
        "unsupported": unsupported[1],
        "by_category": by_category,
    }


def summaries(results: list[CaseResult]) -> dict[str, dict[str, Any]]:
    """Tally each path before and after this change."""
    return {
        f"{path} {stage}": tally(
            [
                (result.category, getattr(result, f"{stage}_pass"))
                for result in results
                if result.path == path
            ]
        )
        for path in PATHS
        for stage in ("before", "current")
    }


def ablations(path: Path = FIXTURE) -> dict[str, dict[str, Any]]:
    """Measure each part of the default policy on each path, for the documentation.

    "folding in partial matches" drops the exact-word rule for partial matches: it
    answers more but grounds an unsupported question, which is why the default keeps
    that rule.
    """
    records, cases = load_cases(path)
    measured = {}
    with _workspace(records) as ask:
        for name, title in (
            ("chat", "chat recall"),
            ("personal", "personal retrieval"),
        ):
            policies: dict[str, TermMatching | None] = {
                "exact words (before)": BEFORE[name],
                "folding, previous framing words": replace(
                    RECORD_MATCHING, stop_words=BEFORE[name].stop_words
                ),
                "framing words, no folding": replace(
                    RECORD_MATCHING, fold_inflections=False
                ),
                "folding in partial matches": replace(
                    RECORD_MATCHING, exact_partial_matches=False
                ),
                "default without irregular forms": replace(
                    RECORD_MATCHING, irregular_forms=False
                ),
                "default (after)": None,
            }
            for label, matching in policies.items():
                measured[f"{title}, {label}"] = tally(
                    [
                        (
                            case["category"],
                            _passes(
                                tuple(case["relevant"]),
                                ask(name, case["question"], matching),
                            ),
                        )
                        for case in cases
                    ]
                )
    return measured


def _cell(value: str) -> str:
    return html.escape(value, quote=False).replace("|", "\\|")


def markdown_summary(
    results: list[CaseResult], measured: dict[str, dict[str, Any]]
) -> str:
    answer_categories = [
        category for category in CATEGORIES if category != "unsupported"
    ]
    lines = [
        "## Private memory matching evaluation",
        "",
        "| Path and policy | "
        + " | ".join(answer_categories)
        + " | Answered | Unsupported grounded |",
        "| --- |" + " ---: |" * (len(answer_categories) + 2),
    ]
    for name, row in measured.items():
        cells = [
            "{}/{}".format(*row["by_category"].get(category, [0, 0]))
            for category in answer_categories
        ]
        lines.append(
            f"| {_cell(name)} | "
            + " | ".join(cells)
            + f" | {row['answered']}/{row['answerable']}"
            + f" | {row['unsupported_grounded']}/{row['unsupported']} |"
        )
    failures = gate_failures(results)
    lines.extend(("", "Known misses of the default policy:", ""))
    lines.extend(
        f"- `{_cell(case_id)}`: {_cell(reason)}"
        for case_id, reason in KNOWN_MISSES.items()
    )
    if not KNOWN_MISSES:
        lines.append("- none")
    lines.extend(
        ("", f"Gate: {'FAIL ' + ', '.join(failures) if failures else 'PASS'}", "")
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=FIXTURE)
    output = parser.add_mutually_exclusive_group()
    output.add_argument(
        "--json", action="store_true", help="emit machine-readable output"
    )
    output.add_argument(
        "--markdown", action="store_true", help="emit a Markdown summary"
    )
    args = parser.parse_args(argv)
    try:
        results = evaluate(args.cases)
        measured = ablations(args.cases) if args.markdown else {}
    except (OSError, UnicodeError, ValueError) as error:
        print(f"evaluation setup failed: {error}", file=sys.stderr)
        return 2

    failures = gate_failures(results)
    summary = summaries(results)
    if args.json:
        print(
            json.dumps(
                {
                    "results": [asdict(result) for result in results],
                    "summary": {**summary, "failures": failures},
                },
                indent=2,
            )
        )
    elif args.markdown:
        print(markdown_summary(results, measured), end="")
    else:
        print("case\tpath\tcategory\tbefore\tcurrent\tgate")
        for result in results:
            key = f"{result.path}:{result.case_id}"
            if key in failures:
                status = "FAIL"
            elif not result.gated:
                status = "reported"
            else:
                status = "known miss" if result.known_miss else "ok"
            print(
                f"{result.case_id}\t{result.path}\t{result.category}\t"
                f"{'PASS' if result.before_pass else 'MISS'}\t"
                f"{'PASS' if result.current_pass else 'MISS'}\t{status}"
            )
        chat, personal = summary["chat current"], summary["personal current"]
        chat_before, personal_before = (
            summary["chat before"],
            summary["personal before"],
        )
        print(
            f"\nPRIVATE_MATCHING_EVAL answered chat {chat['answered']}/{chat['answerable']} "
            f"(before {chat_before['answered']}), personal "
            f"{personal['answered']}/{personal['answerable']} "
            f"(before {personal_before['answered']}); unsupported grounded chat "
            f"{chat['unsupported_grounded']}/{chat['unsupported']} "
            f"(before {chat_before['unsupported_grounded']}), personal "
            f"{personal['unsupported_grounded']}/{personal['unsupported']} "
            f"(before {personal_before['unsupported_grounded']}); "
            f"gate {'FAIL' if failures else 'PASS'}"
        )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Compare literal and inflection-aware public retrieval on human-labeled fictional cases."""

from __future__ import annotations

import argparse
import html
import json
import sys
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import knowledge
from app.knowledge import KnowledgeBase, KnowledgeLoadError, TermMatching

FIXTURE = ROOT / "course" / "fixtures" / "public_retrieval_cases.json"
CATEGORIES = ("literal", "inflection", "paraphrase", "multilingual", "unsupported")
# Lexical matching cannot connect different words with the same meaning, so these
# cases are measured and reported but never gated.
REPORTED_ONLY = frozenset({"paraphrase"})
# Gated cases the default policy still misses, and why. The gate also fails when one
# of these starts to pass, so this list and the lesson stay accurate.
KNOWN_MISSES = {
    "inflection-hiking": (
        "'go' appears in no paragraph or heading, so 'go hiking' shares only one "
        "distinctive word"
    ),
}


@dataclass(frozen=True)
class CaseResult:
    case_id: str
    category: str
    relevant: tuple[str, ...]
    literal: tuple[str, ...]
    current: tuple[str, ...]
    literal_pass: bool
    current_pass: bool
    gated: bool
    known_miss: str | None


def load_cases(path: Path) -> tuple[KnowledgeBase, list[dict[str, Any]]]:
    """Validate the fixture and return its corpus with the labeled cases."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError("public retrieval cases must be a version 1 object")
    cases = data.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("public retrieval cases must contain a non-empty case list")
    corpus = data.get("corpus")
    if not isinstance(corpus, str) or not corpus or Path(corpus).name != corpus:
        raise ValueError("corpus must name a directory next to the fixture")
    base = KnowledgeBase(str(path.parent / corpus))
    available = {document.path for document in base.documents()}
    if not available:
        raise ValueError("the fixture corpus has no Markdown documents")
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
        if not isinstance(relevant, list) or not set(relevant) <= available:
            raise ValueError(f"case {case['id']} names a document outside the corpus")
        if (case["category"] == "unsupported") != (not relevant):
            raise ValueError(
                f"case {case['id']}: only unsupported cases lack documents"
            )
        if not isinstance(case["basis"], str) or not case["basis"].strip():
            raise ValueError(f"case {case['id']} must explain its label")
    gated = {case["id"] for case in cases if case["category"] not in REPORTED_ONLY}
    if not set(KNOWN_MISSES) <= gated:
        raise ValueError(
            f"known misses name no gated case: {sorted(set(KNOWN_MISSES) - gated)}"
        )
    return base, cases


def _paths(
    base: KnowledgeBase, question: str, matching: TermMatching | None
) -> tuple[str, ...]:
    """Return source paths in rank order; None searches with the production default."""
    if matching is None:
        matches = base.search(question)
    else:
        matches = base.search(question, matching=matching)
    return tuple(dict.fromkeys(match.document.path for match in matches))


def _passes(relevant: tuple[str, ...], returned: tuple[str, ...]) -> bool:
    """An answerable case needs a relevant top source; an unsupported one needs none.

    The top source matters because the extractive writer answers from it.
    """
    if not relevant:
        return not returned
    return bool(returned) and returned[0] in relevant


def evaluate(path: Path = FIXTURE) -> list[CaseResult]:
    base, cases = load_cases(path)
    results = []
    for case in cases:
        relevant = tuple(case["relevant"])
        literal = _paths(base, case["question"], knowledge.LITERAL_MATCHING)
        current = _paths(base, case["question"], None)
        results.append(
            CaseResult(
                case_id=case["id"],
                category=case["category"],
                relevant=relevant,
                literal=literal,
                current=current,
                literal_pass=_passes(relevant, literal),
                current_pass=_passes(relevant, current),
                gated=case["category"] not in REPORTED_ONLY,
                known_miss=KNOWN_MISSES.get(case["id"]),
            )
        )
    return results


def gate_failures(results: list[CaseResult]) -> list[str]:
    """Return IDs of gated cases with an unexpected outcome and of any lost answer."""
    return [
        result.case_id
        for result in results
        if (result.gated and result.current_pass != (result.known_miss is None))
        or (result.literal_pass and not result.current_pass)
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


def ablations(path: Path = FIXTURE) -> dict[str, dict[str, Any]]:
    """Measure the parts of the default policy alone and together, for the lesson.

    Each row names the parts it uses; "default (after)" adds section headings as
    context to inflection folding and the distinctive-support guard.
    """
    base, cases = load_cases(path)
    default = knowledge.INFLECTION_MATCHING
    policies: dict[str, TermMatching | None] = {
        "literal matching (before)": knowledge.LITERAL_MATCHING,
        "folding, no guard": replace(
            default, distinctive_support=False, heading_context=False
        ),
        "guard, no folding": replace(
            default, fold_inflections=False, heading_context=False
        ),
        "folding and guard, no headings": replace(default, heading_context=False),
        "default (after)": None,
    }
    return {
        name: tally(
            [
                (
                    case["category"],
                    _passes(
                        tuple(case["relevant"]),
                        _paths(base, case["question"], matching),
                    ),
                )
                for case in cases
            ]
        )
        for name, matching in policies.items()
    }


def _cell(value: str) -> str:
    return html.escape(value, quote=False).replace("|", "\\|")


def markdown_summary(
    results: list[CaseResult], measured: dict[str, dict[str, Any]]
) -> str:
    answer_categories = [
        category for category in CATEGORIES if category != "unsupported"
    ]
    lines = [
        "## Public retrieval evaluation",
        "",
        "| Policy | "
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
    except KnowledgeLoadError as error:
        print(f"evaluation setup failed: {error.code}", file=sys.stderr)
        return 2
    except (OSError, UnicodeError, ValueError) as error:
        print(f"evaluation setup failed: {error}", file=sys.stderr)
        return 2

    failures = gate_failures(results)
    current = tally([(result.category, result.current_pass) for result in results])
    literal = tally([(result.category, result.literal_pass) for result in results])
    if args.json:
        print(
            json.dumps(
                {
                    "results": [asdict(result) for result in results],
                    "summary": {
                        "current": current,
                        "literal": literal,
                        "failures": failures,
                    },
                },
                indent=2,
            )
        )
    elif args.markdown:
        print(markdown_summary(results, measured), end="")
    else:
        print("case\tcategory\tliteral\tcurrent\tgate")
        for result in results:
            if result.case_id in failures:
                status = "FAIL"
            elif not result.gated:
                status = "reported"
            else:
                status = "known miss" if result.known_miss else "ok"
            print(
                f"{result.case_id}\t{result.category}\t"
                f"{'PASS' if result.literal_pass else 'MISS'}\t"
                f"{'PASS' if result.current_pass else 'MISS'}\t{status}"
            )
        print(
            f"\nPUBLIC_RETRIEVAL_EVAL answered {current['answered']}/{current['answerable']} "
            f"(literal {literal['answered']}/{literal['answerable']}); unsupported grounded "
            f"{current['unsupported_grounded']}/{current['unsupported']} "
            f"(literal {literal['unsupported_grounded']}/{literal['unsupported']}); "
            f"gate {'FAIL' if failures else 'PASS'}"
        )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

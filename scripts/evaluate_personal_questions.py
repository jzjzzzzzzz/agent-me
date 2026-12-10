"""Measure grounded answers by question category on one labeled fictional workspace.

The roadmap asks that retrieval quality be measurable "across factual, temporal,
preference, project, and relationship questions". Every question in the fixture is put to
the personal Agent, which answers only with verified records and reviewed relationships.
A case names the records and relationships that must be stated, any that may also be
stated, the answer state, and text the answer must contain, such as a date.

A case is phrased one of three ways:

- ``direct``: the question uses the record's own words, a field word or a routed phrase;
- ``unsupported``: nothing in the workspace answers it, so the answer must be ``unknown``;
- ``reworded``: only meaning connects the question and the record (a synonym, or another
  language). Matching is lexical, so whether these are answered is measured and reported
  but not gated. Answering one with other evidence is still a failure.
"""

from __future__ import annotations

import argparse
import html
import json
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.identity import IdentityStore
from app.memory import Store
from app.memory_models import EntityInput, Entry, RelationshipInput
from app.personal_agent import PersonalAgent
from app.retrieval import PersonalRetriever
from app.retrieval_models import AskRequest

FIXTURE = ROOT / "course" / "fixtures" / "personal_question_cases.json"
CATEGORIES = ("factual", "temporal", "preference", "project", "relationship")
# In the order the reports show them: what must be answered, what must not, what is measured.
PHRASINGS = ("direct", "unsupported", "reworded")
STATUSES = (
    "known",
    "partial",
    "unknown",
    "disputed",
    "inferred",
    "outdated",
    "ambiguous",
)
# Only meaning connects these questions to their records. They need not be answered, but
# they must not be answered with other evidence.
REPORTED_ONLY = frozenset({"reworded"})
_RECORD_FIELDS = frozenset(
    {
        "label",
        "key",
        "content",
        "kind",
        "entity",
        "belief",
        "sensitivity",
        "confidence",
        "valid_from",
        "valid_until",
        "occurred_at",
    }
)
_CASE_FIELDS = frozenset(
    {
        "id",
        "category",
        "phrasing",
        "question",
        "expect",
        "allow",
        "status",
        "contains",
        "basis",
    }
)

# Cases the Agent still gets wrong, and why. The gate also fails when one of these starts
# to pass, so this list and the documentation stay accurate.
_POSSESSED = (
    "a field word answers with the owner's field even when the question gives it to "
    "something else ('my dog's name'); the answer must be unknown"
)
_HAN_QUESTION_WORDS = (
    "Chinese question words (什么, 哪里, 谁) and fillers (我, 的) are required of the record "
    "like content words"
)
_PREFERENCE_AS_STYLE = (
    "outside the question 'What are my preferences?' a preference only shapes presentation, "
    "so a question that asks for one is not answered"
)
_EDGE_NEEDS_ROUTE = (
    "a reviewed relationship is read only on the relationship and project routes; the "
    "question's own predicate word ('mentors', 'friends', 'work') does not reach it"
)
_PROJECT_ROUTE_LISTS_EVERY_EDGE = (
    "the project route lists every relationship of the owner, including an employer, a "
    "mentor and a friend"
)
_SHARED_TARGET = "only the subject's own relationships are read, not those of others to the same project"
_VALIDITY_NOT_SHOWN = (
    "'since when', 'how long' and 'until when' are not read as framing, and an answer does "
    "not show a record's declared validity"
)
_FOLDED_SINGLE_WORD = (
    "'living' folds to 'live', the only word left of the question, and meets 'Lives in "
    "Berlin'; chat answers this phrase from the role field"
)
KNOWN_MISSES: dict[str, str] = {
    "factual-reworded-work": _FOLDED_SINGLE_WORD,
    "factual-zh-hometown": _HAN_QUESTION_WORDS,
    "factual-zh-hobby": _HAN_QUESTION_WORDS,
    "factual-zh-person": _HAN_QUESTION_WORDS,
    "factual-zh-person-alias": _HAN_QUESTION_WORDS,
    "factual-unsupported-possessed-name": _POSSESSED,
    "factual-unsupported-possessed-job": _POSSESSED,
    "factual-unsupported-name-of": _POSSESSED,
    "factual-unsupported-possessed-skills": _POSSESSED,
    "factual-unsupported-zh-possessed-name": _POSSESSED,
    "temporal-since-when": _VALIDITY_NOT_SHOWN,
    "temporal-how-long": _VALIDITY_NOT_SHOWN,
    "temporal-until-when": _VALIDITY_NOT_SHOWN,
    "preference-what-do-i-prefer": _PREFERENCE_AS_STYLE,
    "preference-topic": _PREFERENCE_AS_STYLE,
    "preference-topic-noun": _PREFERENCE_AS_STYLE,
    "preference-preferred": _PREFERENCE_AS_STYLE,
    "preference-favorite": _PREFERENCE_AS_STYLE,
    "preference-yes-no": _PREFERENCE_AS_STYLE,
    "preference-like": _PREFERENCE_AS_STYLE,
    "preference-how-like": _PREFERENCE_AS_STYLE,
    "preference-when": _PREFERENCE_AS_STYLE,
    "preference-zh-topic": _PREFERENCE_AS_STYLE,
    "preference-style": _PREFERENCE_AS_STYLE,
    "project-working-on": _PROJECT_ROUTE_LISTS_EVERY_EDGE,
    "project-my-projects": _PROJECT_ROUTE_LISTS_EVERY_EDGE,
    "project-which-projects": _EDGE_NEEDS_ROUTE,
    "project-zh-my-projects": _PROJECT_ROUTE_LISTS_EVERY_EDGE,
    "project-zh-doing": _EDGE_NEEDS_ROUTE,
    "project-unsupported-possessed": _POSSESSED,
    "relationship-predicate-verb": _EDGE_NEEDS_ROUTE,
    "relationship-predicate-noun": _EDGE_NEEDS_ROUTE,
    "relationship-predicate-plural": _EDGE_NEEDS_ROUTE,
    "relationship-where-work": _EDGE_NEEDS_ROUTE,
    "relationship-who-works-at": _EDGE_NEEDS_ROUTE,
    "relationship-work-with": _EDGE_NEEDS_ROUTE,
    "relationship-other-work-with": _SHARED_TARGET,
}


@dataclass(frozen=True)
class CaseResult:
    case_id: str
    category: str
    phrasing: str
    question: str
    expected_status: str
    status: str
    expect: tuple[str, ...]
    allow: tuple[str, ...]
    stated: tuple[str, ...]
    # Stated evidence the case neither expects nor allows.
    wrong: tuple[str, ...]
    missing_text: tuple[str, ...]
    passed: bool
    # Whether the outcome is acceptable: a pass, or a reworded question left unanswered.
    acceptable: bool
    known_miss: str | None


def _labels(
    items: Any, fields: frozenset[str], required: set[str], what: str
) -> set[str]:
    if not isinstance(items, list) or not items:
        raise ValueError(
            f"personal question cases must contain a non-empty {what} list"
        )
    labels: set[str] = set()
    for index, item in enumerate(items):
        if not isinstance(item, dict) or not required <= set(item) <= fields:
            raise ValueError(f"{what} {index} has an invalid shape")
        label = item["label"]
        if not isinstance(label, str) or not label or label in labels:
            raise ValueError(f"{what} {index} has a missing or duplicate label")
        labels.add(label)
    return labels


def load_cases(path: Path) -> dict[str, Any]:
    """Validate the fixture and return it."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != 1:
        raise ValueError("personal question cases must be a version 1 object")
    entities = _labels(
        data.get("entities"),
        frozenset({"label", "kind", "name", "aliases"}),
        {"label", "kind", "name", "aliases"},
        "entity",
    )
    if data.get("owner") not in entities:
        raise ValueError("the owner must be one of the entities")
    records = _labels(
        data.get("records"), _RECORD_FIELDS, {"label", "key", "content"}, "record"
    )
    for record in data["records"]:
        if record.get("entity", data["owner"]) not in entities:
            raise ValueError(
                f"record {record['label']} names an entity outside the fixture"
            )
    edge_fields = frozenset({"label", "from", "predicate", "to", "evidence"})
    edges = _labels(
        data.get("relationships"), edge_fields, set(edge_fields), "relationship"
    )
    for edge in data["relationships"]:
        if (
            not {edge["from"], edge["to"]} <= entities
            or edge["evidence"] not in records
        ):
            raise ValueError(
                f"relationship {edge['label']} names something outside the fixture"
            )
    if entities & records or entities & edges or records & edges:
        raise ValueError("entity, record and relationship labels must be distinct")
    cases = data.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("personal question cases must contain a non-empty case list")
    citable = records | edges
    seen: set[str] = set()
    for index, case in enumerate(cases):
        required = {"id", "category", "phrasing", "question", "expect", "basis"}
        if not isinstance(case, dict) or not required <= set(case) <= _CASE_FIELDS:
            raise ValueError(f"case {index} has an invalid shape")
        if not isinstance(case["id"], str) or not case["id"] or case["id"] in seen:
            raise ValueError(f"case {index} has a missing or duplicate ID")
        seen.add(case["id"])
        name = case["id"]
        if case["category"] not in CATEGORIES or case["phrasing"] not in PHRASINGS:
            raise ValueError(f"case {name} has an unknown category or phrasing")
        if not name.startswith(case["category"] + "-"):
            raise ValueError(f"case {name} must start with its category")
        if not isinstance(case["question"], str) or not case["question"].strip():
            raise ValueError(f"case {name} has an empty question")
        for field in ("expect", "allow", "contains"):
            values = case.get(field, [])
            if not isinstance(values, list) or not all(
                isinstance(value, str) and value for value in values
            ):
                raise ValueError(f"case {name} has an invalid {field} list")
        if not set(case["expect"]) | set(case.get("allow", [])) <= citable:
            raise ValueError(
                f"case {name} names a record or relationship outside the fixture"
            )
        if set(case["expect"]) & set(case.get("allow", [])):
            raise ValueError(
                f"case {name} both expects and merely allows the same evidence"
            )
        unsupported = case["phrasing"] == "unsupported"
        if unsupported != (not case["expect"]):
            raise ValueError(f"case {name}: only unsupported cases expect no evidence")
        if unsupported and (case.get("allow") or case.get("contains")):
            raise ValueError(
                f"case {name}: an unsupported case allows no evidence or text"
            )
        status = case.get("status", "unknown" if unsupported else "known")
        if status not in STATUSES or unsupported != (status == "unknown"):
            raise ValueError(f"case {name} has an invalid status")
        if not isinstance(case["basis"], str) or not case["basis"].strip():
            raise ValueError(f"case {name} must explain its label")
    if not set(KNOWN_MISSES) <= seen:
        raise ValueError(
            f"known misses name no case: {sorted(set(KNOWN_MISSES) - seen)}"
        )
    return data


Ask = Callable[[str], tuple[str, tuple[str, ...], str]]


@contextmanager
def _workspace(fixture: dict[str, Any]) -> Iterator[Ask]:
    """Seed the confirmed fixture in a temporary workspace and yield a question function.

    The function returns the answer state, the sorted labels of the records and
    relationships the answer states, and the answer text. Labels are sorted because
    evidence with equal scores follows its random IDs, and a case passes on the set alone.
    """
    with TemporaryDirectory(prefix="agent-me-personal-questions-") as directory:
        store = Store(directory)
        identity = IdentityStore(store)
        entities, records, labels = {}, {}, {}
        for item in fixture["entities"]:
            new = identity.add(
                EntityInput(
                    kind=item["kind"], name=item["name"], aliases=item["aliases"]
                )
            )
            identity.confirm(new["id"], new["revision"])
            entities[item["label"]] = new["id"]
        identity.bind_owner(entities[fixture["owner"]])
        for item in fixture["records"]:
            values = {
                key: value
                for key, value in item.items()
                if key not in {"label", "entity"}
            }
            if "entity" in item:
                values["entity_id"] = entities[item["entity"]]
            new = store.add(Entry(**values))
            store.confirm(new["id"], [], new["revision"])
            records[item["label"]] = new["id"]
            labels[f"memory/{new['id']}"] = item["label"]
        for item in fixture["relationships"]:
            new = identity.relate(
                RelationshipInput(
                    from_entity_id=entities[item["from"]],
                    to_entity_id=entities[item["to"]],
                    predicate=item["predicate"],
                    evidence_id=records[item["evidence"]],
                )
            )
            identity.confirm(new["id"], new["revision"], relationship=True)
            labels[f"relationship/{new['id']}"] = item["label"]
        agent = PersonalAgent(PersonalRetriever(store))

        def ask(question: str) -> tuple[str, tuple[str, ...], str]:
            answer = agent.ask(AskRequest(question=question, include_documents=False))
            paths = {item.id: item.path.split("@")[0] for item in answer.evidence}
            stated = {
                # An entity's own label is named as such; it is neither record nor edge.
                labels.get(
                    paths[claim.claim.evidence_id], paths[claim.claim.evidence_id]
                )
                for claim in answer.claims
            }
            return answer.status, tuple(sorted(stated)), answer.answer

        yield ask


def evaluate(path: Path = FIXTURE) -> list[CaseResult]:
    fixture = load_cases(path)
    results = []
    with _workspace(fixture) as ask:
        for case in fixture["cases"]:
            unsupported = case["phrasing"] == "unsupported"
            expected_status = case.get("status", "unknown" if unsupported else "known")
            expect = tuple(case["expect"])
            allow = tuple(case.get("allow", []))
            status, stated, text = ask(case["question"])
            missing_text = tuple(
                part for part in case.get("contains", []) if part not in text
            )
            # Every stated record reaches the owner as part of the answer, so one unrelated
            # record fails the case even when the expected ones are also stated.
            wrong = tuple(sorted(set(stated) - set(expect) - set(allow)))
            passed = (
                status == expected_status
                and set(expect) <= set(stated)
                and not wrong
                and not missing_text
            )
            results.append(
                CaseResult(
                    case_id=case["id"],
                    category=case["category"],
                    phrasing=case["phrasing"],
                    question=case["question"],
                    expected_status=expected_status,
                    status=status,
                    expect=expect,
                    allow=allow,
                    stated=stated,
                    wrong=wrong,
                    missing_text=missing_text,
                    passed=passed,
                    acceptable=passed
                    or (case["phrasing"] in REPORTED_ONLY and not wrong),
                    known_miss=KNOWN_MISSES.get(case["id"]),
                )
            )
    return results


def gate_failures(results: list[CaseResult]) -> list[str]:
    """Return the cases whose outcome differs from the one recorded for them."""
    return [
        result.case_id
        for result in results
        if result.acceptable != (result.known_miss is None)
    ]


def summary(results: list[CaseResult]) -> dict[str, dict[str, list[int]]]:
    """Count passed and total cases for each category and phrasing, with a total row.

    For ``unsupported`` the first number counts the questions answered anyway: the ones
    that did not stay ``unknown``.
    """
    rows = {
        name: {phrasing: [0, 0] for phrasing in PHRASINGS}
        for name in (*CATEGORIES, "all")
    }
    for result in results:
        counted = (
            not result.passed if result.phrasing == "unsupported" else result.passed
        )
        for name in (result.category, "all"):
            rows[name][result.phrasing][0] += counted
            rows[name][result.phrasing][1] += 1
    return rows


def _cell(value: str) -> str:
    return html.escape(value, quote=False).replace("|", "\\|")


def markdown_summary(results: list[CaseResult]) -> str:
    failures = gate_failures(results)
    lines = [
        "## Personal question evaluation",
        "",
        "| Category | Direct answered | Unsupported answered | Reworded answered (reported) |",
        "| --- | ---: | ---: | ---: |",
    ]
    for name, row in summary(results).items():
        cells = " | ".join("{}/{}".format(*row[phrasing]) for phrasing in PHRASINGS)
        lines.append(f"| {name} | {cells} |")
    lines.extend(("", "Known misses:", ""))
    reasons: dict[str, list[str]] = {}
    for case_id, reason in KNOWN_MISSES.items():
        reasons.setdefault(reason, []).append(case_id)
    lines.extend(
        f"- {_cell(reason)}: "
        + ", ".join(f"`{_cell(case_id)}`" for case_id in case_ids)
        for reason, case_ids in reasons.items()
    )
    if not KNOWN_MISSES:
        lines.append("- none")
    lines.extend(
        ("", f"Gate: {'FAIL ' + ', '.join(failures) if failures else 'PASS'}", "")
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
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
    except (OSError, UnicodeError, ValueError) as error:
        print(f"evaluation setup failed: {error}", file=sys.stderr)
        return 2

    failures = gate_failures(results)
    counts = summary(results)
    if args.json:
        print(
            json.dumps(
                {
                    "results": [asdict(result) for result in results],
                    "summary": {**counts, "failures": failures},
                },
                indent=2,
                ensure_ascii=False,
            )
        )
    elif args.markdown:
        print(markdown_summary(results), end="")
    else:
        print("case\tphrasing\texpected\tactual\tstated\tgate")
        for result in results:
            if result.case_id in failures:
                gate = "FAIL"
            elif result.known_miss:
                gate = "known miss"
            else:
                gate = "ok" if result.passed else "reported"
            print(
                f"{result.case_id}\t{result.phrasing}\t{result.expected_status}\t"
                f"{result.status}\t{','.join(result.stated) or '-'}\t"
                f"{'PASS' if result.passed else 'MISS'} ({gate})"
            )
        total = counts["all"]
        by_category = ", ".join(
            "{} {}/{}".format(name, *counts[name]["direct"]) for name in CATEGORIES
        )
        print(
            "\nPERSONAL_QUESTIONS_EVAL direct answered {}/{} ({}); "
            "unsupported answered {}/{}; reworded answered {}/{} (reported); gate {}".format(
                *total["direct"],
                by_category,
                *total["unsupported"],
                *total["reworded"],
                "FAIL" if failures else "PASS",
            )
        )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

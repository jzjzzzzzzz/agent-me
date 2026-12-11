"""Accountability acceptance: the roadmap's owner questions over one fictional workspace.

The roadmap's long-term test is that an owner can ask what the twin knows, where that came
from, when it changed, what it is uncertain about, why it answered or acted as it did, and
whether a record can be corrected or deleted. Each case states the expected route, status
and text.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.agency import Agency
from app.agency_models import PermissionInput, ToolInvocation
from app.learning import LearningPipeline
from app.memory import Entry, Store
from app.memory_models import IngestionInput, SourceInput
from app.personal_agent import PersonalAgent
from app.retrieval import PersonalRetriever
from app.retrieval_models import AskRequest


@dataclass(frozen=True)
class EvaluationResult:
    case_id: str
    expected: str
    actual: str
    passed: bool


def evaluate():
    results = []
    with TemporaryDirectory(prefix="agent-me-accountability-eval-") as directory:
        db = Store(directory)
        agent = PersonalAgent(PersonalRetriever(db))

        def add(key, content, *, confirm=True, replace=(), **metadata):
            item = db.add(Entry(key=key, content=content, **metadata))
            if confirm:
                db.confirm(item["id"], list(replace))
            return item

        def check(case_id, request, intent, status, present=(), absent=()):
            answer = agent.ask(AskRequest(**request))
            dumped = answer.model_dump_json()
            passed = answer.intent == intent and answer.status == status
            passed &= all(text in answer.answer for text in present)
            passed &= all(text not in dumped for text in absent)
            passed &= all(
                claim.verdict == "verified"
                for claim in answer.claims
                if claim.claim.belief == "known"
            )
            results.append(
                EvaluationResult(
                    case_id,
                    f"{intent}/{status}",
                    f"{answer.intent}/{answer.status}",
                    bool(passed),
                )
            )

        check(
            "empty-workspace-has-nothing-uncertain",
            {"question": "What are you uncertain about?"},
            "uncertainty",
            "unknown",
            ["no confirmed records yet"],
        )
        add("identity.name", "Alex Example")
        old = add("projects.current", "Building a weather notes app")
        add("projects.current", "Building a trail map app", replace=[old["id"]])
        add("identity.birthplace", "Born in Porto", belief="disputed")
        add("identity.language", "Probably Rust", belief="inferred", confidence=0.4)
        add(
            "identity.health",
            "SensitiveMaple",
            sensitivity="sensitive",
            belief="inferred",
        )
        add("identity.nickname", "PendingCedar", confirm=False)
        removed = add("identity.city", "DeletedBirch")
        db.delete(removed["id"])
        pipeline = LearningPipeline(db)
        source = pipeline.register(SourceInput(kind="document", name="Trail journal"))
        pipeline.approve(source["id"], expected_revision=source["revision"])
        pipeline.ingest(
            source["id"], IngestionInput(content="fact goals.current: Finish the demo")
        )
        learned = next(item for item in db.entries() if item["key"] == "goals.current")
        db.confirm(learned["id"], [])
        hidden = ["SensitiveMaple", "PendingCedar", "DeletedBirch"]

        check(
            "what-do-you-know",
            {"question": "What do you know about me?"},
            "profile",
            "partial",
            ["Alex Example", "Building a trail map app"],
            hidden + ["Building a weather notes app"],
        )
        check(
            "where-did-that-come-from",
            {"question": "Where did that come from?"},
            "provenance",
            "partial",
            ["entered by you directly", 'approved document source "Trail journal"'],
            hidden,
        )
        check(
            "provenance-of-one-field",
            {"question": "How do you know my name?"},
            "provenance",
            "known",
            ["identity.name: Alex Example", "first recorded"],
            hidden + ["Trail journal"],
        )
        check(
            "when-did-it-change",
            {"question": "When did it change?"},
            "changes",
            "partial",
            [
                "replaced the earlier record: Building a weather notes app",
                "4 other record(s) have not changed",
            ],
            hidden,
        )
        check(
            "unchanged-field-says-so",
            {"question": "Has my name changed?"},
            "changes",
            "known",
            ["None of these records has changed", "Alex Example"],
            hidden,
        )
        check(
            "what-are-you-uncertain-about",
            {"question": "What are you uncertain about?"},
            "uncertainty",
            "disputed",
            ["Born in Porto", "Probably Rust", "1 candidate(s) await your review"],
            hidden + ["Alex Example"],
        )
        check(
            "sensitive-uncertainty-needs-opt-in",
            {"question": "What are you uncertain about?", "allow_sensitive": True},
            "uncertainty",
            "disputed",
            ["SensitiveMaple"],
            ["PendingCedar", "DeletedBirch"],
        )
        check(
            "certainty-of-a-settled-field",
            {"question": "How sure are you about my name?"},
            "uncertainty",
            "known",
            ["No confirmed record is currently marked"],
            hidden + ["Born in Porto"],
        )
        check(
            "why-did-you-answer-this-way",
            {"question": "Why did you say my name is Alex Example?"},
            "explanation",
            "known",
            [
                "no model wrote them",
                "the question names this field",
                "1 pending candidate(s)",
            ],
            hidden,
        )
        check(
            "can-i-correct-or-delete-it",
            {"question": "Can I delete my birthplace?"},
            "control",
            "disputed",
            ["agent-me memory delete", "never changes a record"],
            hidden,
        )
        check(
            "deleted-record-leaves-no-trail",
            {"question": "Where did my city come from?"},
            "provenance",
            "unknown",
            ["no confirmed record"],
            hidden,
        )
        check(
            "pending-record-is-not-described",
            {"question": "Can I delete my nickname?"},
            "control",
            "unknown",
            ["no confirmed record"],
            hidden,
        )
        check(
            "chinese-provenance",
            {"question": "我的名字是从哪里来的？"},
            "provenance",
            "known",
            ["由你直接录入"],
            hidden,
        )
        check(
            "chinese-uncertainty",
            {"question": "你不确定什么？"},
            "uncertainty",
            "disputed",
            ["Born in Porto", "等待你审核"],
            hidden,
        )
        check(
            "owner-question-is-not-a-provenance-question",
            {"question": "Where was I born?"},
            "recall",
            "disputed",
            ["Born in Porto"],
            hidden + ["entered by you directly"],
        )
        check(
            "world-question-is-not-a-control-question",
            {"question": "Can I delete the staging database?"},
            "recall",
            "unknown",
            (),
            hidden + ["agent-me memory delete"],
        )
        before = db.export()
        agent.ask(AskRequest(question="Can you forget that?"))
        results.append(
            EvaluationResult(
                "asking-to-forget-changes-nothing",
                "unchanged",
                "unchanged"
                if db.export()["entries"] == before["entries"]
                else "changed",
                db.export()["entries"] == before["entries"],
            )
        )

        # "... or act this way?": the twin's own actions, from the local agency log.
        agency = Agency(db)
        rule = "Every action starts as a plan you request"
        check(
            "no-action-recorded",
            {"question": "Why did you act this way?"},
            "actions",
            "known",
            ["No action has been recorded", rule],
            hidden,
        )
        for tool in ("tasks.create", "notes.create"):
            agency.configure(
                tool,
                PermissionInput(
                    enabled=True, labels=["public", "private", "sensitive"]
                ),
                1,
            )

        def plan(tool, title, **options):
            arguments = {"title": title}
            if tool == "notes.create":
                arguments["content"] = "PrivateWillow"
            return agency.plan(
                ToolInvocation(
                    tool=tool, arguments=arguments, idempotency_key=title, **options
                )
            )

        done = plan("tasks.create", "Rehearse the demo", source_ids=[learned["id"]])
        agency.approve(done["id"], done["revision"], done["digest"])
        agency.execute(done["id"])
        plan("notes.create", "Venue ideas", intent="recommend")
        plan("tasks.create", "Refill the SensitiveOak kit", sensitivity="sensitive")
        undo = f"agent-me action rollback {done['id']} --yes"
        private = hidden + ["SensitiveOak", "PrivateWillow"]
        check(
            "why-did-you-act-this-way",
            {"question": "Why did you act this way?"},
            "actions",
            "known",
            [
                rule,
                "tasks.create: Rehearse the demo (completed)",
                "intent: you requested this action",
                "permission: tasks.create permission revision 2, data label private",
                "basis: goals.current: Finish the demo",
                "approval: you approved this exact plan",
                "result: created task",
                "undo: " + undo,
                "notes.create: Venue ideas (recommended)",
                "it has no effects and cannot be approved or run",
                "1 action(s) carry the sensitive label and are not shown",
            ],
            private,
        )
        check(
            "sensitive-action-needs-opt-in",
            {"question": "What have you done?", "allow_sensitive": True},
            "actions",
            "known",
            ["Refill the SensitiveOak kit (planned)", "approval: not approved"],
            ["PendingCedar", "DeletedBirch", "PrivateWillow"],
        )
        check(
            "one-action-by-its-title",
            {"question": "What did you do about the venue?"},
            "actions",
            "known",
            ["notes.create: Venue ideas (recommended)"],
            private + ["Rehearse the demo"],
        )
        check(
            "can-i-undo-it",
            {"question": "How do I undo that task?"},
            "actions",
            "known",
            [
                "undo: " + undo,
                "Asking never approves, runs, cancels or reverses an action.",
            ],
            private + ["Venue ideas"],
        )
        check(
            "answer-or-act-covers-both",
            {"question": "Why did you answer or act this way?"},
            "explanation",
            "partial",
            [
                "no model wrote them",
                "Actions: 3 recorded (1 completed, 1 planned, 1 recommended)",
            ],
            private,
        )
        check(
            "chinese-actions",
            {"question": "你为什么这样做？"},
            "actions",
            "known",
            [
                "每个行动都始于你提出的计划",
                "撤销：" + undo,
                "依据：goals.current: Finish the demo",
            ],
            private,
        )
        check(
            "owner-past-is-not-an-action-question",
            {"question": "What did I do in 2025?"},
            "timeline",
            "unknown",
            (),
            private + ["agent-me action"],
        )
        check(
            "answer-question-is-not-an-action-question",
            {"question": "Why did you write that?"},
            "recall",
            "unknown",
            (),
            private + ["agent-me action"],
        )
        before = agency.plans(), agency.tasks()
        agent.ask(AskRequest(question="Can you undo that?"))
        results.append(
            EvaluationResult(
                "asking-to-undo-changes-nothing",
                "unchanged",
                "unchanged"
                if (agency.plans(), agency.tasks()) == before
                else "changed",
                (agency.plans(), agency.tasks()) == before,
            )
        )
    return results


def main():
    results = evaluate()
    print("case\texpected\tactual\tresult")
    for result in results:
        print(
            f"{result.case_id}\t{result.expected}\t{result.actual}\t"
            f"{'PASS' if result.passed else 'FAIL'}"
        )
    passed = sum(result.passed for result in results)
    print(f"\nACCOUNTABILITY_EVAL {passed}/{len(results)} passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())

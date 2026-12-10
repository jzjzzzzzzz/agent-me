"""Answers about the twin's own actions, read from the local agency log.

"Why did you act this way?" is answered with what the log holds for each plan: the owner
request that started it, the tool permission and memory revisions it was bound to, the
approval, the tool result, and the command that reverses it. Nothing here plans, approves,
executes, cancels or rolls back an action, and no model is called.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import UTC, datetime

from .identity_schema import records
from .knowledge import RECORD_MATCHING, RecordQuery
from .memory_models import TemporalQuery
from .retrieval_models import AskRequest, PersonalEvidence

# Plans described in full by one answer; the rest are counted.
MAX_ACTIONS = 5
# A word that names a tool family selects that family instead of being looked for in a title.
_FAMILIES = {"tasks.": ("task", "tasks", "任务"), "notes.": ("note", "notes", "笔记")}
# A cited memory is quoted up to this length; its reference opens the whole record.
_BASIS_CHARS = 160
_STATUSES = (
    "completed",
    "approved",
    "planned",
    "failed",
    "rolled_back",
    "cancelled",
    "recommended",
)


def _at(value: str) -> str:
    return datetime.fromisoformat(value).astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")


def _log(store):
    """The owner's plans, newest first, with each plan's events and the stored tasks."""
    owner = store.owner_id
    with store.connect() as db:
        plans = [item for item in records(db, "action_plans") if item["owner_id"] == owner]
        events = {}
        for event in records(db, "action_events"):
            events.setdefault(event["plan_id"], []).append(event)
        tasks = {item["id"]: item for item in records(db, "tasks")}
    plans.sort(key=lambda item: datetime.fromisoformat(item["updated_at"]), reverse=True)
    return plans, events, tasks


def _target(plan, tasks):
    arguments = plan["invocation"]["arguments"]
    return tasks.get(arguments["task_id"]) if "task_id" in arguments else arguments


def _one_line(text: str, limit: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _summary(plan, tasks) -> str:
    target = _target(plan, tasks)
    # A completion names its task; the task may since have been removed.
    if not target:
        return f"task {plan['invocation']['arguments']['task_id']}"
    return _one_line(target["title"], 160)


def _selected(store, request: AskRequest, topic: str | None):
    """Return the plans a question is about, the ones withheld as sensitive, and the log."""
    plans, events, tasks = _log(store)
    families, query = (), None
    if topic:
        words = set(re.findall(r"[a-z]+", topic))
        families = tuple(
            prefix
            for prefix, names in _FAMILIES.items()
            if any(name in words or (not name.isascii() and name in topic) for name in names)
        )
        named = " ".join(name for names in _FAMILIES.values() for name in names)
        query = RecordQuery.of(topic, RECORD_MATCHING).without(named, RECORD_MATCHING)
    shown, withheld = [], 0
    for plan in plans:
        call = plan["invocation"]
        if call["sensitivity"] == "sensitive" and not request.allow_sensitive:
            withheld += 1
            continue
        if families and not call["tool"].startswith(families):
            continue
        if query is not None and query.folded:
            target = _target(plan, tasks) or {}
            text = " ".join(
                str(target.get(field) or "") for field in ("title", "description", "content")
            )
            if query.overlap(text, RECORD_MATCHING)[0] < 0.75:
                continue
        shown.append(plan)
    return shown, withheld, events, tasks


def _path(plan) -> str:
    return f"action/{plan['id']}@{plan['revision']}"


def evidence_for(store, request: AskRequest, topic: str | None) -> list[PersonalEvidence]:
    """One piece of evidence for each action a question is about, newest first.

    The value states the action and its current status; any later change gives the plan a new
    revision, so a claim drafted from an earlier state no longer verifies.
    """
    from .retrieval import evidence

    shown, _, _, tasks = _selected(store, request, topic)
    return [
        evidence(
            kind="action_record",
            path=_path(plan),
            revision=plan["revision"],
            field=plan["invocation"]["tool"],
            value=f"{_summary(plan, tasks)} ({plan['status']})",
            source="owner_request",
            belief="known",
            sensitivity=plan["invocation"]["sensitivity"],
            observed_at=plan["updated_at"],
            score=0.85,
            reasons=["intent"],
        )
        for plan in shown[:MAX_ACTIONS]
    ]


def _basis(plan, readable, zh: bool) -> str:
    """The memories a plan cited, quoted only while they are still the revision it cited."""
    cited = []
    for memory_id, revision in sorted(plan["source_revisions"].items()):
        row = readable.get(memory_id)
        reference = f"[memory/{memory_id}@{revision}]"
        if row is not None and row["revision"] == revision:
            cited.append(f"{row['key']}: {_one_line(row['content'], _BASIS_CHARS)} {reference}")
        else:
            cited.append(
                reference
                + (
                    "（未引用原文：此后已更改、删除或不可显示）"
                    if zh
                    else " (not quoted: changed, removed or withheld since)"
                )
            )
    if cited:
        return ("；" if zh else "; ").join(cited)
    return (
        "未引用任何记忆；你的请求是唯一依据"
        if zh
        else "no memory cited; your request is the only reason"
    )


def _trace(plan, events, readable, zh: bool) -> list[str]:
    """What the log holds for one plan: intent, permission, basis, approval, result, undo."""
    call, status = plan["invocation"], plan["status"]
    tool, plan_id = call["tool"], plan["id"]
    last = {(event["stage"], event["outcome"]): event["created_at"] for event in events}
    recommended = status == "recommended" or ("intent", "recommended") in last
    asked = _at(plan["created_at"])
    lines = [
        (
            f"意图：你在 {asked} 请求了一条建议；建议没有任何效果，也不能被批准或执行"
            if zh
            else f"intent: you asked for a recommendation {asked}; "
            "it has no effects and cannot be approved or run"
        )
        if recommended
        else (
            f"意图：你在 {asked} 请求了这个行动"
            if zh
            else f"intent: you requested this action {asked}"
        )
    ]
    if not recommended:
        lines.append(
            f"权限：{tool} 权限第 {plan['permission_revision']} 版，数据标签 {call['sensitivity']}"
            if zh
            else f"permission: {tool} permission revision {plan['permission_revision']}, "
            f"data label {call['sensitivity']}"
        )
    lines.append(("依据：" if zh else "basis: ") + _basis(plan, readable, zh))
    approved = last.get(("approval", "approved"))
    if approved:
        digest = plan["digest"][:12]
        lines.append(
            f"批准：你在 {_at(approved)} 批准了这份计划（摘要 {digest}…）"
            if zh
            else f"approval: you approved this exact plan (digest {digest}…) {_at(approved)}"
        )
    elif not recommended:
        lines.append(
            "批准：尚未批准，因此没有执行" if zh else "approval: not approved, so nothing has run"
        )
    result = plan["result"]
    if result:
        kind = (
            ("任务" if zh else "task") if result["table"] == "tasks" else ("笔记" if zh else "note")
        )
        done = _at(last.get(("execution", "completed"), plan["updated_at"]))
        if tool == "tasks.complete" and not result["changed"]:
            effect = (
                f"{kind} {result['id']} 此前已完成，没有改动"
                if zh
                else f"{kind} {result['id']} was already completed; nothing changed"
            )
        elif tool == "tasks.complete":
            effect = (
                f"在 {done} 将{kind} {result['id']} 标记为已完成"
                if zh
                else f"marked {kind} {result['id']} completed {done}"
            )
        else:
            effect = (
                f"在 {done} 创建了{kind} {result['id']}"
                if zh
                else f"created {kind} {result['id']} {done}"
            )
        reversed_at = last.get(("rollback", "rolled_back"))
        if reversed_at:
            effect += f"；已在 {_at(reversed_at)} 撤销" if zh else f"; reversed {_at(reversed_at)}"
    elif status == "failed":
        effect = (
            f"第 {plan['attempts']} 次执行失败，全部写入已回滚"
            if zh
            else f"failed on attempt {plan['attempts']}; every write was rolled back"
        )
    elif status == "cancelled":
        cancelled = _at(last.get(("cancellation", "cancelled"), plan["updated_at"]))
        effect = (
            f"已在 {cancelled} 取消，没有任何效果" if zh else f"cancelled {cancelled}; no effects"
        )
    else:
        effect = "无" if zh else "none"
        blocked = sum(1 for event in events if event["outcome"] == "blocked")
        if blocked:
            effect += (
                f"；有 {blocked} 次执行因权限或数据已变化而被阻止"
                if zh
                else f"; {blocked} run(s) were blocked because a permission or its data had changed"
            )
    lines.append(("结果：" if zh else "result: ") + effect)
    if status == "completed":
        lines.append(
            f"撤销：agent-me action rollback {plan_id} --yes"
            "（只撤销这一效果；若产出此后已改动则会拒绝）"
            if zh
            else f"undo: agent-me action rollback {plan_id} --yes "
            "(reverses exactly this effect; refused if the output has changed since)"
        )
    elif status in {"planned", "approved", "failed", "recommended"}:
        lines.append(
            f"取消：agent-me action cancel {plan_id}"
            if zh
            else f"cancel: agent-me action cancel {plan_id}"
        )
    return lines


_RULE = (
    "每个行动都始于你提出的计划，只有在你批准并执行后才会运行；记忆、文档或模型回复都无法触发行动。",
    "Every action starts as a plan you request and runs only after you approve and execute it; "
    "a memory, a document or a model reply cannot start one.",
)


def describe(store, request: AskRequest, acts, topic: str | None, zh: bool):
    """Return ``(status, heading, lines)`` describing the verified action evidence ``acts``."""
    shown, withheld, events, _ = _selected(store, request, topic)
    plans = {_path(plan): plan for plan in shown}
    # A cited memory is read like any other record: confirmed, current, and sensitive only
    # with the per-question opt-in.
    readable = {
        row["record"]["id"]: row["record"]
        for row in store.select(
            TemporalQuery(allow_sensitive=request.allow_sensitive, include_uncertain=True)
        )
    }
    lines, listed = [], 0
    for item in acts:
        plan = plans.get(item.path)
        if plan is None:
            continue
        listed += 1
        lines.append(f"{item.field}: {item.value} [{item.path}]")
        lines.extend("  " + text for text in _trace(plan, events.get(plan["id"], []), readable, zh))
    if listed:
        status = "known"
        heading = _RULE[0 if zh else 1] + (
            "已记录的行动（最新在前）：" if zh else " Recorded actions, newest first:"
        )
        more = len(shown) - listed
        if more > 0:
            lines.append(
                f"另有 {more} 个相符的行动未列出；agent-me action list 会显示全部计划。"
                if zh
                else f"{more} more matching action(s) are not listed; "
                "agent-me action list shows every plan."
            )
    elif shown:
        # Recorded, but none fits the caller's evidence limits or one changed while answering.
        status = "unknown"
        heading = (
            f"有 {len(shown)} 个相符的行动记录，但在本次回答的限制内无法列出。"
            if zh
            else f"{len(shown)} matching action(s) are recorded but could not be listed "
            "within this answer's limits."
        )
    elif topic:
        status = "unknown"
        heading = "没有与此相符的行动记录。" if zh else "No recorded action matches that."
        if recorded := _selected(store, request, None)[0]:
            lines.append(
                f"共记录了 {len(recorded)} 个行动；问“你做了什么？”可以列出它们。"
                if zh
                else f"{len(recorded)} action(s) are recorded; "
                'ask "What have you done?" to list them.'
            )
    else:
        # An empty log is a definite answer; a log that is only withheld is not.
        status = "unknown" if withheld else "known"
        heading = (
            ("没有可以显示的行动记录。" if zh else "No recorded action can be shown.")
            if withheld
            else ("目前没有任何行动记录。" if zh else "No action has been recorded. ")
            + _RULE[0 if zh else 1]
        )
    if withheld:
        lines.append(
            f"有 {withheld} 个行动带有敏感标签，因此没有显示；在本次提问中允许敏感记录后才会列出。"
            if zh
            else f"{withheld} action(s) carry the sensitive label and are not shown; "
            "allow sensitive records for this question to include them."
        )
    if listed:
        lines.append(
            "提问不会批准、执行、取消或撤销任何行动。在浏览器中：“管理本地工具与行动”。"
            if zh
            else "Asking never approves, runs, cancels or reverses an action. "
            "In the browser: Manage local tools & actions."
        )
    return status, heading, lines


def summary(store, zh: bool) -> str:
    """One line on the recorded actions, for a question that asks about answers and actions."""
    plans = _log(store)[0]
    if not plans:
        return ("行动：目前没有任何行动记录。" if zh else "Actions: none recorded. ") + _RULE[
            0 if zh else 1
        ]
    counts = Counter(plan["status"] for plan in plans)
    states = ("、" if zh else ", ").join(
        f"{status} {counts[status]}" if zh else f"{counts[status]} {status}"
        for status in _STATUSES
        if counts[status]
    )
    return (
        f"行动：已记录 {len(plans)} 个（{states}）。每个都由你提出，未经你批准并执行不会运行。"
        "问“你为什么这样做？”可以查看每个行动的意图、权限、依据、结果和撤销方式。"
        if zh
        else f"Actions: {len(plans)} recorded ({states}). Each was requested by you, and none "
        'runs unless you approve and execute it. Ask "Why did you act this way?" for each '
        "one's intent, permission, basis, result and undo."
    )

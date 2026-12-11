"""Accountability questions about the twin's own records and actions.

An owner can ask where a belief came from, when it changed, what is uncertain, why an answer
was given, and whether a record can be corrected or deleted. Each question is answered from
the same confirmed records as any other, described by the record's stored source, revision
snapshots, belief state, selection reasons and review controls. An owner can also ask what
the twin did and why; that is answered from the local agency log (see action_account.py).
Nothing here calls a model, changes a record or an action, or reads a pending, deleted or
unapproved sensitive value.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

from . import action_account
from .identity import canonical_alias
from .memory_models import TemporalQuery
from .retrieval_models import AskRequest, PersonalEvidence, RetrievalResult

ACCOUNTABILITY = frozenset(
    {"provenance", "changes", "uncertainty", "explanation", "control", "actions"}
)
# A declared confidence below this is reported as uncertain even where the belief is "known".
LOW_CONFIDENCE = 0.5
_MAX_HISTORY = 4
_MAX_CHAIN = 5
_MAX_EXACT_COMMANDS = 3

_VERB = r"(?:correct|edit|amend|delete|remove|erase|forget)"
_CHANGED = r"(?:chang(?:e|ed)|updated|edited|corrected|replaced|superseded)"
_SAY = r"(?:answer|say|respond|reply|think|believe|tell me|conclude|claim)"
_ACT = r"(?:act|do|behave)"
_DID = (
    r"(?:create|make|add|write|complete|finish|plan|run|execute|cancel|"
    r"created|made|added|wrote|written|completed|finished|planned|ran|executed|cancelled)"
)
_UNDO = r"(?:undo|revert|reverse|roll back|rollback|cancel)"
# Verbs only a tool performs. "Why did you write that?" may be about an answer, so the other
# verbs need the question to name a task, note, plan or action.
_TOOL_VERBS = frozenset(
    "create created complete completed execute executed cancel cancelled".split()
)
_TOOL_NOUNS = r"\b(?:action|actions|plan|plans|task|tasks|note|notes)\b"
# The roadmap's own wording asks about both: "Why did you answer or act this way?".
_ANSWER_OR_ACT = rf"why (?:did|do|would) you {_SAY} or {_ACT}(?: (?P<topic>.+))?"
# Checked in order. A pattern must cover the whole question, so "When did I change jobs?"
# stays a timeline question and "Where do I come from?" stays a question about the owner.
_ENGLISH = tuple(
    (intent, re.compile(pattern))
    for intent, pattern in (
        (
            "control",
            rf"(?:can|could|may|how (?:do|can|could|would|should)) (?:i|you|we) {_VERB}"
            rf"(?:(?:,| or| and) {_VERB})*(?: (?P<topic>.+))?",
        ),
        ("changes", rf"when (?:did|was|were|has|have) (?P<topic>.+?) (?:last )?{_CHANGED}"),
        ("changes", r"(?:has|have|did) (?P<topic>.+?) (?:ever )?chang(?:e|ed)(?: over time)?"),
        ("changes", r"how (?:has|have|did) (?P<topic>.+?) chang(?:e|ed)(?: over time)?"),
        ("changes", r"what (?:has |have )?changed(?: (?:in|about|for|with) (?P<topic>.+))?"),
        (
            "changes",
            r"(?:show (?:me )?|what is |what's )?(?:the )?(?:change|revision|edit) history"
            r"(?: (?:of|for) (?P<topic>.+))?",
        ),
        ("changes", r"what (?:was|were) (?P<topic>.+?) (?:before|previously)"),
        ("provenance", r"where (?:did|does|do) (?P<topic>.+?) (?:come|came|originate) from"),
        ("provenance", r"where did you (?:learn|get|hear|find)(?: about)?(?: (?P<topic>.+))?"),
        ("provenance", r"how do you know(?: about)?(?: (?P<topic>.+))?"),
        ("provenance", r"who told you(?: about)?(?: (?P<topic>.+))?"),
        (
            "provenance",
            r"(?:what is|what's|what are) (?:the|your) sources?"
            r"(?: (?:of|for|behind) (?P<topic>.+))?",
        ),
        (
            "uncertainty",
            r"what (?:are|were) you (?:uncertain|unsure|not sure|not certain)"
            r"(?: (?:about|of)(?: (?P<topic>.+))?)?",
        ),
        (
            "uncertainty",
            r"how (?:sure|certain|confident) are you(?: (?:about|of|that|in) (?P<topic>.+))?",
        ),
        (
            "uncertainty",
            r"are you (?:sure|certain|confident|uncertain|unsure)"
            r"(?: (?:about|of|that) (?P<topic>.+))?",
        ),
        (
            "uncertainty",
            r"(?:what|which)(?: of)?(?: (?:my|your|the))?"
            r"(?: (?:memories|records|facts|beliefs|information|things))? (?:is|are) "
            r"(?:disputed|uncertain|inferred|outdated|unverified|in doubt)",
        ),
        ("explanation", _ANSWER_OR_ACT),
        ("explanation", rf"why (?:did|do|would) you {_SAY}(?: (?P<topic>.+))?"),
        (
            "explanation",
            r"how did you (?:decide|arrive at|come up with|reach|get)(?: (?P<topic>.+))?",
        ),
        ("explanation", r"explain (?:your|that|this|the) (?:answer|reasoning|response)"),
        (
            "explanation",
            r"what is (?:your|the) (?:evidence|basis|reasoning)(?: (?:for|behind) (?P<topic>.+))?",
        ),
        ("actions", rf"why did you {_ACT}(?: (?P<topic>.+))?"),
        ("actions", rf"why did you (?P<did>{_DID})(?: (?P<topic>.+))?"),
        ("actions", r"what (?:have|did) you (?:done|do)(?: (?P<topic>.+))?"),
        (
            "actions",
            r"(?:what|which) (?P<topic>actions?|tasks?|notes?) (?:have|did) you "
            rf"(?:taken|take|performed|perform|{_DID})",
        ),
        (
            "actions",
            r"(?:show|list)(?: me)? (?:your|the|all your)(?: recent| latest| last)? actions?",
        ),
        (
            "actions",
            rf"(?:can|could|may|how (?:do|can|could|would|should)) (?:i|you|we) (?P<undo>{_UNDO})"
            r"(?: (?P<topic>.+))?",
        ),
    )
)
# Words that point back at an earlier answer instead of naming a record. /ask keeps no
# conversation, so a question made only of these is answered for the owner's whole profile.
_REFERENTS = frozenset(
    "it that this those these them they so way like the your my answer answers response reply "
    "conclusion anything something everything any of all me about you know what said record "
    "records memory memories information data here".split()
)
_CHINESE = (
    (
        "control",
        "更正或删除 修改或删除 可以更正 可以修改 可以删除 可以删掉 可以忘记 能更正 能修改 能删除 "
        "能删掉 能忘记 能不能删 怎么删除 如何删除 怎么更正 如何更正 怎么修改 如何修改 怎么让你忘记",
    ),
    (
        "changes",
        "什么时候变 何时变 什么时候改 何时改 什么时候更新 何时更新 变更历史 修改历史 修改记录 "
        "变更记录 有没有变 变过吗 改过吗 之前是什么 以前是什么",
    ),
    (
        "provenance",
        "是从哪里来的 从哪里来 从哪来 来自哪里 来源是什么 的来源 出处 你是怎么知道 你怎么知道 "
        "谁告诉你 从哪里知道 从哪知道 哪里得知",
    ),
    (
        "uncertainty",
        "你不确定 不确定的 哪些不确定 有争议的 哪些有争议 没把握 不太确定 你有多确定 你确定吗 "
        "你有把握",
    ),
    (
        "explanation",
        "为什么这样回答 为什么这么回答 为什么这样说 为什么这么说 为什么说 为什么认为 为什么觉得 "
        "依据是什么 根据是什么 怎么得出 如何得出 解释你的回答 解释一下你的回答",
    ),
)
# Asked about the twin ("你"), so "我做了什么？" stays a question about the owner's own past.
_CHINESE_ACTIONS = (
    "你为什么这样做 你为什么这么做 你为什么那样做 你为什么要这样做 你为什么创建 你为什么完成 "
    "你为什么执行 你为什么添加 你做了什么 你都做了什么 你做了哪些 你做过什么 你做过哪些 "
    "你执行了什么 你执行了哪些 你执行过 你采取了 你的操作 你的行动 操作记录 行动记录"
)
_CHINESE_UNDO = "可以撤销 能撤销 能不能撤销 能否撤销 怎么撤销 如何撤销"
# Words that point at an action, as _ACTION_REFERENTS does for English.
_CHINESE_ACTION_WORDS = (
    "撤销",
    "行动",
    "操作",
    "计划",
    "怎么",
    "如何",
    "最近",
    "上一个",
    "上次",
    "刚才",
)
# What follows "为什么这样回答" when the question also asks about acting.
_CHINESE_OR_ACT = ("或者行动", "或行动", "或者操作", "或操作", "或者这样做", "或这样做")
_CHINESE_FILLER = frozenset("我你它这那个条些可以能吗呢么的是了请问们什哪 ")
# Words that point at an action or the acting instead of naming what an action was about.
_ACTION_REFERENTS = _REFERENTS | frozenset(
    "for so far recently lately last latest recent action actions just now today yesterday "
    "ever yet already did do done took take taken performed perform ran run executed execute "
    "planned plan plans created create made make added add wrote write written completed "
    "complete finished finish cancelled cancel undo reverse revert rollback roll back with to "
    "on in behalf us i we".split()
)
_PUNCTUATION = " \t?!.。？！,，;；:：\"'“”‘’"


def _clean(question: str) -> str:
    return canonical_alias(question).replace("’", "'").strip(_PUNCTUATION)


def _topic(text: str | None) -> str | None:
    text = re.sub(r"^(?:that|about) (?=\S)", "", (text or "").strip(_PUNCTUATION))
    words = re.findall(r"\w+", text)
    return text if any(word not in _REFERENTS for word in words) else None


def _action_topic(text: str | None) -> str | None:
    """What an action question names: a tool family ("task") or words of a title."""
    kept = []
    for word in re.findall(r"\w+", text or ""):
        word = "".join(char for char in word if char not in _CHINESE_FILLER)
        if word and word not in _ACTION_REFERENTS:
            kept.append(word)
    return " ".join(kept) or None


def asks_about_acting(question: str) -> bool:
    """Whether a question about an answer also asks about actions ("answer or act")."""
    text = _clean(question)
    return bool(re.fullmatch(_ANSWER_OR_ACT, text)) or any(
        phrase in text for phrase in _CHINESE_OR_ACT
    )


def route(question: str):
    """Return ``(intent, topic)`` for an accountability question, else ``None``.

    ``topic`` names the records asked about; ``None`` means the question only points back
    at an earlier answer ("Where did that come from?").
    """
    text = _clean(question)
    for intent, pattern in _ENGLISH:
        match = pattern.fullmatch(text)
        if match is None:
            continue
        if intent == "actions":
            groups = match.groupdict()
            named = groups.get("topic") or ""
            topic = _action_topic(named)
            about_tool = re.search(_TOOL_NOUNS, named)
            # "Can I cancel my subscription?" is about the world, not about an action.
            if groups.get("undo") and topic and not (about_tool or re.search(r"\byour?\b", named)):
                return None
            if groups.get("did") and not about_tool and (topic or groups["did"] not in _TOOL_VERBS):
                return None
            return intent, topic
        topic = _topic(match.groupdict().get("topic"))
        # "Where do I come from?" asks about the owner's origins, not a record's source.
        if intent == "provenance" and (match.groupdict().get("topic") or "") in {"i", "we"}:
            return None
        # "Can I delete the staging database?" is about the world, not about a record.
        if intent == "control" and topic and not re.search(r"\b(?:my|mine|me|our)\b", topic):
            return None
        return intent, topic
    for intent, phrases in _CHINESE:
        for phrase in phrases.split():
            if phrase in text:
                rest = text.replace(phrase, "", 1)
                for also in _CHINESE_OR_ACT if intent == "explanation" else ():
                    rest = rest.replace(also, "", 1)
                rest = rest.strip(_PUNCTUATION + "吗呢么的")
                return intent, rest if set(rest) - _CHINESE_FILLER else None
    undo = [phrase for phrase in _CHINESE_UNDO.split() if phrase in text]
    asked = [phrase for phrase in _CHINESE_ACTIONS.split() if phrase in text]
    if asked or undo:
        rest = text
        for phrase in (*asked, *undo, *_CHINESE_ACTION_WORDS):
            rest = rest.replace(phrase, "")
        topic = _action_topic(rest)
        # "我可以撤销订阅吗？" is about the world, not about an action.
        if not asked and topic and not re.search("你|操作|行动|计划|任务|笔记", text):
            return None
        return "actions", topic
    return None


def topic_of(request: AskRequest, intent: str) -> str | None:
    found = route(request.question)
    if found is not None and found[0] == intent:
        return found[1]
    # An explicitly chosen intent treats the whole question as the topic.
    named = _action_topic if intent == "actions" else _topic
    return named(_clean(request.question)) if found is None else None


def inner_request(request: AskRequest, intent: str) -> AskRequest:
    """The ordinary question whose records an accountability question is about."""
    topic = topic_of(request, intent)
    return request.model_copy(
        update={"question": topic or request.question, "intent": "auto" if topic else "profile"}
    )


def is_uncertain(item: PersonalEvidence) -> bool:
    return item.belief != "known" or (
        item.confidence is not None and item.confidence < LOW_CONFIDENCE
    )


def _status(answers, fallback="unknown"):
    known = any(item.belief == "known" for item in answers)
    for belief in ("disputed", "outdated", "inferred"):
        if any(item.belief == belief for item in answers):
            return "partial" if known else belief
    return "known" if known else fallback


def _memory_ref(item: PersonalEvidence):
    match = re.fullmatch(r"memory/([^@]+)@(\d+)", item.path)
    return (match.group(1), int(match.group(2))) if match else None


def _history(store, item: PersonalEvidence, allow_sensitive: bool):
    """Earlier values of one current memory: its own confirmed revisions, then replaced records."""
    from .retrieval import evidence

    reference = _memory_ref(item)
    if item.kind != "memory_value" or reference is None:
        return []
    record_id, _ = reference
    records = {row["id"]: row for row in store.entries(include_superseded=True)}
    current = records.get(record_id)
    if current is None:
        return []
    earlier = []
    for row in reversed(store.revisions(record_id)):
        if row["change"] == "confirmed" and row["content"] != item.value:
            earlier.append(row)
    chain, seen = [record_id], {record_id}
    while chain and len(seen) <= _MAX_CHAIN:
        target = chain.pop()
        for row in records.values():
            if row["superseded_by"] == target and row["id"] not in seen:
                seen.add(row["id"])
                chain.append(row["id"])
                if row["status"] == "superseded" and row["owner_id"] == current["owner_id"]:
                    earlier.append(row)
    found, values = [], set()
    for row in earlier:
        if row["sensitivity"] == "sensitive" and not allow_sensitive:
            continue
        if (row["id"], row["content"]) in values:
            continue
        values.add((row["id"], row["content"]))
        found.append(
            evidence(
                kind="memory_value",
                path=f"memory/{row['id']}@{row['revision']}",
                revision=row["revision"],
                entity_id=row["entity_id"],
                field=row["key"],
                value=row["content"],
                source=row["source"],
                belief="outdated",
                sensitivity=max(
                    (row["sensitivity"], item.sensitivity),
                    key={"public": 0, "private": 1, "sensitive": 2}.__getitem__,
                ),
                confidence=row["confidence"],
                observed_at=row["updated_at"],
                occurred_at=row["occurred_at"],
                valid_from=row["valid_from"],
                valid_until=row["valid_until"],
                score=0.5,
                reasons=["intent"],
                purpose="context",
            )
        )
    return found[:_MAX_HISTORY]


def _all_uncertain(retriever, request: AskRequest):
    from .retrieval import evidence

    selected = retriever.store.select(
        TemporalQuery(
            as_of=request.as_of,
            known_at=request.known_at,
            allow_sensitive=request.allow_sensitive,
            include_uncertain=True,
        )
    )
    found = []
    for row in selected:
        item = row["record"]
        if request.minimum_confidence is not None and (
            item["confidence"] is None or item["confidence"] < request.minimum_confidence
        ):
            continue
        found.append(
            evidence(
                kind="memory_value",
                path=f"memory/{item['id']}@{item['revision']}",
                revision=item["revision"],
                entity_id=item["entity_id"],
                field=item["key"],
                value=item["content"],
                source=item["source"],
                belief=row["effective_belief"],
                sensitivity=row["effective_sensitivity"],
                confidence=item["confidence"],
                observed_at=item["updated_at"],
                occurred_at=item["occurred_at"],
                valid_from=item["valid_from"],
                valid_until=item["valid_until"],
                score=0.85,
                reasons=["intent"],
            )
        )
    return found


def _budget(items, request: AskRequest):
    from .retrieval import context_record

    chosen, used = [], 0
    for item in items:
        cost = len(context_record(item)) + (2 if chosen else 0)
        if len(chosen) >= request.limit or used + cost > request.max_context_chars:
            continue
        chosen.append(item)
        used += cost
    return chosen, used


def retrieve(retriever, request: AskRequest, intent: str, plain) -> RetrievalResult:
    """``plain(request)`` runs ordinary retrieval and never routes back here."""
    base = plain(inner_request(request, intent))
    style = [item for item in base.evidence if item.purpose == "presentation"]
    if intent == "actions":
        # The agency log, not a memory record, answers; a confirmed style still applies.
        acts = action_account.evidence_for(retriever.store, request, topic_of(request, intent))
        chosen, used = _budget(acts + style[:1], request)
        return RetrievalResult(
            intent=intent,
            status="known" if any(item.purpose == "answer" for item in chosen) else "unknown",
            evidence=chosen,
            entities=[],
            context_chars=used,
            trace=[
                dict(stage="route", outcome="completed", count=1),
                dict(stage="retrieve", outcome="completed", count=len(acts)),
                dict(stage="budget", outcome="completed", count=len(chosen)),
            ],
        )
    if base.blocker is not None:
        return base.model_copy(update={"intent": intent})
    answers = [item for item in base.evidence if item.purpose == "answer"]
    fallback = "unknown"
    if intent == "uncertainty":
        confirmed = bool(answers)
        if topic_of(request, intent) is None:
            # The whole workspace, not only the owner's profile; retrieval adds the values
            # it found in conflict, which no single record declares.
            everything = _all_uncertain(retriever, request)
            confirmed = confirmed or bool(everything)
            conflicts = {item.path: item for item in answers if item.belief == "disputed"}
            answers = [conflicts.pop(item.path, item) for item in everything] + list(
                conflicts.values()
            )
        order = {"disputed": 0, "outdated": 1, "inferred": 2, "unknown": 3, "known": 4}
        answers = sorted(
            (item for item in answers if is_uncertain(item)),
            key=lambda item: (order[item.belief], item.path),
        )
        fallback = "known" if confirmed else "unknown"
        chosen, used = _budget(answers + style[:1], request)
    elif intent == "changes":
        ordered = []
        for item in answers:
            ordered.append(item)
            ordered.extend(_history(retriever.store, item, request.allow_sensitive))
        unique = list({item.id: item for item in ordered}.values())
        chosen, used = _budget(unique + style[:1], request)
    else:
        chosen, used = list(base.evidence), base.context_chars
    return RetrievalResult(
        intent=intent,
        status=_status([item for item in chosen if item.purpose == "answer"], fallback),
        evidence=chosen,
        entities=base.entities,
        unlinked=base.unlinked,
        context_chars=used,
        trace=[
            stage
            if stage["stage"] != "budget"
            else dict(stage="budget", outcome="completed", count=len(chosen))
            for stage in (item.model_dump() for item in base.trace)
        ],
    )


def _when(value: str | None) -> str:
    if not value:
        return "?"
    moment = datetime.fromisoformat(value).astimezone(UTC)
    return moment.strftime("%Y-%m-%d %H:%M UTC")


_CHANGES = {
    "created": ("创建为待确认候选", "created as a candidate"),
    "edited": ("内容被编辑，重新待确认", "edited, pending review again"),
    "confirmed": ("由你确认", "confirmed by you"),
    "superseded": ("被新记录替换", "replaced by a newer record"),
    "corroborated": ("被另一来源再次印证", "corroborated by another source"),
}
_REASONS = {
    "intent": ("这类问题所要求的记录", "this kind of question asks for it"),
    "field": ("问题指明了这个字段", "the question names this field"),
    "lexical": ("内容与问题用词相符", "its words match the question"),
    "alias": ("属于问题所指的对象", "it belongs to the subject you asked about"),
    "relationship": ("由已确认的关系关联", "a confirmed relationship links it"),
    "preference": ("已确认的偏好，仅影响表达方式", "a confirmed preference, used for presentation"),
}
_INTENTS = {
    "recall": ("回忆", "recall"),
    "profile": ("个人档案", "profile"),
    "preferences": ("偏好", "preferences"),
    "projects": ("项目", "projects"),
    "timeline": ("时间线", "timeline"),
    "relationships": ("关系", "relationships"),
}


def _source(store, item: PersonalEvidence, allow_sensitive: bool, zh: bool) -> str:
    source = item.source
    if item.kind == "document_excerpt":
        return f"摘自文件 {item.path}" if zh else f"quoted from the file {item.path}"
    if item.kind == "entity_label":
        return "你确认的身份记录" if zh else "an identity record you confirmed"
    if item.kind == "relationship":
        return (
            f"依据已确认记忆 {source.removeprefix('memory:')}"
            if zh
            else f"backed by confirmed memory {source.removeprefix('memory:')}"
        )
    if source == "manual":
        return "由你直接录入" if zh else "entered by you directly"
    if source.startswith("turn:"):
        turn = source.removeprefix("turn:")
        return f"摘自你的聊天消息 {turn}" if zh else f"captured from your chat message {turn}"
    if source.startswith("memory:"):
        origin = source.removeprefix("memory:")
        return f"恢复自记忆版本 {origin}" if zh else f"restored from memory revision {origin}"
    if source.startswith("source:"):
        from .learning import LearningPipeline

        source_id = source.removeprefix("source:")
        known = {row["id"]: row for row in LearningPipeline(store).sources()}.get(source_id)
        if known is None:
            return (
                f"来自已删除的学习来源 {source_id}"
                if zh
                else f"learned from a source that has since been removed ({source_id})"
            )
        if known["sensitivity"] == "sensitive" and not allow_sensitive:
            return (
                "来自已授权的敏感学习来源（名称未显示）"
                if zh
                else "learned from an approved sensitive source (name withheld)"
            )
        return (
            f"来自已授权的{known['kind']}来源“{known['name']}”（{source_id}）"
            if zh
            else f'learned from the approved {known["kind"]} source "{known["name"]}" ({source_id})'
        )
    return source


def _label(item: PersonalEvidence, zh: bool) -> str:
    if item.kind == "document_excerpt":
        return "来源原文" if zh else "Source quotation"
    return item.field


def _state(item: PersonalEvidence, zh: bool) -> str:
    notes = []
    if item.belief != "known":
        notes.append(item.belief)
    if item.confidence is not None and item.confidence < LOW_CONFIDENCE:
        notes.append(("置信度 " if zh else "confidence ") + f"{item.confidence:.2f}")
    return f" [{', '.join(notes)}]" if notes else ""


def _leads_to(records, start: str, target: str) -> bool:
    """Whether the record ``start`` is ``target`` or was replaced, in turn, by it."""
    seen = set()
    while start is not None and start not in seen:
        if start == target:
            return True
        seen.add(start)
        start = (records.get(start) or {}).get("superseded_by")
    return False


def _commands(record_id, revision, zh: bool):
    return [
        f"  更正：agent-me memory edit {record_id} --expected-revision {revision} "
        '--content "…"（确认前重新待审核）'
        if zh
        else f"  correct: agent-me memory edit {record_id} --expected-revision {revision} "
        '--content "…" (pending again until you confirm it)',
        f"  删除：agent-me memory delete {record_id} --yes（同时清除其全部版本快照）"
        if zh
        else f"  delete: agent-me memory delete {record_id} --yes "
        "(also removes all of its revision snapshots)",
    ]


def compose(retriever, request: AskRequest, result: RetrievalResult, accepted, zh: bool):
    """Return ``(status, heading, lines)`` for an accountability answer.

    ``accepted`` are the claims that passed live verification; only their evidence and the
    history kept as context are described.
    """
    store, intent = retriever.store, result.intent
    by_id = {item.id: item for item in result.evidence}
    answers = [by_id[item.claim.evidence_id] for item in accepted]
    if intent == "actions":
        return action_account.describe(store, request, answers, topic_of(request, intent), zh)
    status, heading, lines = _describe(retriever, request, result, answers, zh)
    if intent == "explanation" and asks_about_acting(request.question):
        lines = [*lines, action_account.summary(store, zh)]
    return status, heading, lines


def _describe(retriever, request: AskRequest, result: RetrievalResult, answers, zh: bool):
    """Describe memory records by their source, history, state, selection or controls."""
    store, intent = retriever.store, result.intent
    history = [item for item in result.evidence if item.purpose == "context"]
    records = {row["id"]: row for row in store.entries(include_superseded=True)}
    pending = sum(1 for row in records.values() if row["status"] == "pending")
    lines = []

    def line(item):
        return f"{_label(item, zh)}{_state(item, zh)}: {item.value} [{item.path}]"

    if intent == "uncertainty":
        for item in answers:
            lines.append(line(item))
        if pending:
            lines.append(
                f"另有 {pending} 条候选等待你审核，确认前不会用于回答。"
                if zh
                else f"{pending} candidate(s) await your review and are not used in answers."
            )
        if answers:
            heading = (
                "以下已确认记录并不确定（有争议、推断、过期或置信度低）："
                if zh
                else "These confirmed records are uncertain "
                "(disputed, inferred, outdated or low confidence):"
            )
        elif result.status == "known":
            heading = (
                "当前没有已确认记录被标记为有争议、推断、过期或低置信度。"
                if zh
                else "No confirmed record is currently marked disputed, inferred, "
                "outdated or low confidence."
            )
        else:
            heading = (
                "还没有已确认的记录，因此无从判断不确定之处。"
                if zh
                else "There are no confirmed records yet, so nothing is uncertain."
            )
        return result.status, heading, lines

    if not answers:
        heading = "没有与此相关的已确认记录。" if zh else "I have no confirmed record about that."
        if result.status == "ambiguous":
            heading = (
                "对象不明确，请提供实体 ID 或完整名称。"
                if zh
                else "The subject is ambiguous; specify an entity ID or full name."
            )
        return ("ambiguous" if result.status == "ambiguous" else "unknown"), heading, lines

    if intent == "provenance":
        heading = "以下是每条记录的来源：" if zh else "Here is where each record came from:"
        for item in answers:
            detail = [_source(store, item, request.allow_sensitive, zh)]
            reference = _memory_ref(item)
            record = records.get(reference[0]) if reference else None
            if record is not None and item.kind == "memory_value":
                detail.append(
                    f"首次记录于 {_when(record['created_at'])}"
                    if zh
                    else f"first recorded {_when(record['created_at'])}"
                )
                detail.append(
                    f"第 {item.revision} 版，最近审核于 {_when(item.observed_at)}"
                    if zh
                    else f"revision {item.revision}, last reviewed {_when(item.observed_at)}"
                )
            lines.append(line(item))
            lines.append("  " + ("；" if zh else "; ").join(detail))
    elif intent == "changes":
        heading = "以下是这些记录的变更历史：" if zh else "Here is how these records changed:"
        blocks = []
        for item in answers:
            reference = _memory_ref(item)
            if item.kind != "memory_value" or reference is None:
                blocks.append((False, [line(item)]))
                continue
            earlier_values, replaced = {}, []
            for earlier in history:
                origin = _memory_ref(earlier)
                if origin is None or not _leads_to(records, origin[0], reference[0]):
                    continue
                if origin[0] == reference[0]:
                    earlier_values[origin[1]] = earlier
                else:
                    replaced.append(earlier)
            # Ordered by time, then revision; a replacement sorts with the confirmation it made.
            events = []
            for row in store.revisions(reference[0]):
                label = _CHANGES.get(row["change"])
                text = label[0 if zh else 1] if label else row["change"]
                version = f"（第 {row['revision']} 版）" if zh else f" (revision {row['revision']})"
                was = earlier_values.get(row["revision"])
                value = f": {was.value} [{was.path}]" if was else ""
                events.append(
                    (
                        row["updated_at"],
                        row["revision"],
                        f"{_when(row['updated_at'])} · {text}{version}{value}",
                    )
                )
            for earlier in replaced:
                note = "替换了此前的记录" if zh else "replaced the earlier record"
                events.append(
                    (
                        earlier.observed_at or "",
                        float("inf"),
                        f"{_when(earlier.observed_at)} · {note}: {earlier.value} [{earlier.path}]",
                    )
                )
            changed = bool(earlier_values or replaced)
            blocks.append(
                (changed, [line(item), *("  " + text for *_, text in sorted(events, reverse=True))])
            )
        whole_profile = topic_of(request, intent) is None
        if not any(changed for changed, _ in blocks):
            heading = (
                "这些记录自确认以来内容没有变化。"
                if zh
                else "None of these records has changed since you confirmed it."
            )
            if not whole_profile:
                lines = [text for _, block in blocks for text in block]
        else:
            # Asked about everything, only what changed is worth listing.
            shown = [block for changed, block in blocks if changed or not whole_profile]
            lines = [text for block in shown for text in block]
            rest = len(blocks) - len(shown)
            if rest:
                lines.append(
                    f"其余 {rest} 条记录自确认以来没有变化。"
                    if zh
                    else f"{rest} other record(s) have not changed since you confirmed them."
                )
    elif intent == "explanation":
        inner = inner_request(request, intent)
        from .retrieval import route_intent

        kind = _INTENTS[route_intent(inner, accountable=False)][0 if zh else 1]
        names = {item["id"]: item["name"] for item in retriever.identity.entities()}
        subjects = [names[item] for item in result.entities if item in names]
        heading = (
            f"回答只来自你已确认的记录，没有调用模型。我把问题理解为“{kind}”类问题"
            + (f"，对象是 {'、'.join(subjects)}" if subjects else "")
            + "。选用依据："
            if zh
            else "Answers come only from your confirmed records; no model wrote them. "
            f"I read the question as a {kind} question"
            + (f" about {', '.join(subjects)}" if subjects else "")
            + ". Each record was used because:"
        )
        for item in answers:
            reasons = [_REASONS[reason][0 if zh else 1] for reason in item.reasons]
            lines.append(line(item))
            lines.append("  " + ("；" if zh else "; ").join(reasons or ["—"]))
        superseded = sum(1 for row in records.values() if row["status"] == "superseded")
        lines.append(
            f"未使用：{pending} 条待确认候选、{superseded} 条已被替换的记录，"
            "以及未在本次提问中明确允许的敏感记录。"
            if zh
            else f"Not used: {pending} pending candidate(s), {superseded} superseded record(s), "
            "and sensitive records unless you allow them for the question."
        )
    else:
        heading = (
            "可以。下列每条记录都能更正或删除；提问本身不会改动任何记录。"
            if zh
            else "Yes. Each record below can be corrected or deleted; "
            "asking a question never changes a record."
        )
        memories = [item for item in answers if item.kind == "memory_value"]
        # Exact commands for a few records; one template when the whole profile is listed.
        exact = len(memories) <= _MAX_EXACT_COMMANDS
        for item in answers:
            lines.append(line(item))
            reference = _memory_ref(item)
            if item.kind == "memory_value" and reference is not None:
                if exact:
                    lines.extend(_commands(*reference, zh))
            elif item.kind == "document_excerpt":
                lines.append(
                    "  更正或删除：直接编辑或移除该 Markdown 文件"
                    if zh
                    else "  correct or delete: edit or remove that Markdown file"
                )
            else:
                lines.append(
                    "  更正或删除：在“管理身份与关系”中操作，删除前会先预览范围"
                    if zh
                    else "  correct or delete: use identity review; a deletion is previewed first"
                )
        if memories and not exact:
            lines.append(
                "方括号内是 memory/<ID>@<版本>，代入以下命令："
                if zh
                else "Each bracket is memory/<id>@<revision>; use them in:"
            )
            lines.extend(_commands("<id>", "<revision>", zh))
        lines.append(
            "在浏览器中：“我的档案与记忆”里的编辑与删除。删除不会清除聊天记录、导出或备份中的副本。"
            if zh
            else "In the browser: Edit and Delete under Profile & memories. Deleting does not "
            "remove copies in chat transcripts, exports or backups."
        )
    return result.status, heading, lines

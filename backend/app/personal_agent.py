"""Grounded personal answers: literal atomic values, live evidence checks and inspectable traces."""

from uuid import uuid4

from . import accountability
from .retrieval import PersonalRetriever, context_record, field_facet
from .retrieval_models import AskRequest, AtomicClaim, PersonalAnswer, VerifiedClaim

_SHOWN_UNLINKED = 5


def _claim(item):
    return AtomicClaim(
        **{
            field: getattr(item, field)
            for field in ("kind", "entity_id", "field", "value", "belief", "confidence")
        },
        evidence_id=item.id,
    )


def _validity(item, zh):
    """A record's declared validity as dates, or nothing when it declares none."""
    start, end = ((value or "")[:10] for value in (item.valid_from, item.valid_until))
    if start and end:
        return f"（有效期 {start} 至 {end}）" if zh else f" (valid {start} to {end})"
    if start:
        return f"（自 {start} 起有效）" if zh else f" (valid from {start})"
    if end:
        return f"（有效至 {end}）" if zh else f" (valid until {end})"
    return ""


class ClaimVerifier:
    def __init__(self, retriever: PersonalRetriever):
        self.retriever = retriever

    @staticmethod
    def against(claims, authority):
        sources = {item.id: item for item in authority.evidence}
        results = []
        for claim in claims:
            item = sources.get(claim.evidence_id)
            if item is None:
                verdict, reason = "unsupported", "not_in_current_context"
            elif item.purpose != "answer":
                verdict, reason = "unsupported", "presentation_not_fact"
            elif any(
                getattr(claim, field) != getattr(item, field)
                for field in ("kind", "entity_id", "field", "value", "belief", "confidence")
            ):
                verdict, reason = "unsupported", "altered_claim"
            elif item.belief != "known":
                verdict, reason = "uncertain", "uncertain_belief"
            else:
                verdict, reason = "verified", "exact_source_value"
            results.append(VerifiedClaim(claim=claim, verdict=verdict, reason=reason))
        return results

    def verify(self, request: AskRequest, claims: list[AtomicClaim]):
        # Caller-provided evidence text is never authority. Re-run current retrieval.
        return self.against(claims, self.retriever.retrieve(request))


class PersonalAgent:
    def __init__(self, retriever: PersonalRetriever):
        self.retriever = retriever
        self.verifier = ClaimVerifier(retriever)

    def ask(self, request: AskRequest):
        if request.history is not None:
            from .adaptive import adaptive_answer

            return adaptive_answer(self.retriever, request)
        retrieved = self.retriever.retrieve(request)
        drafts = [_claim(item) for item in retrieved.evidence if item.purpose == "answer"]
        authority = self.retriever.retrieve(request)
        checked = self.verifier.against(drafts, authority)
        # Never emit obsolete private text simply to explain that verification rejected it.
        accepted = [item for item in checked if item.verdict != "unsupported"]
        kept_ids = {item.claim.evidence_id for item in accepted}
        sources = [
            item for item in authority.evidence if item.id in kept_ids or item.purpose != "answer"
        ]
        known = any(item.verdict == "verified" for item in accepted)
        uncertain = any(item.verdict == "uncertain" for item in accepted)
        status = (
            "partial"
            if known and uncertain
            else "known"
            if known
            else authority.status
            if accepted or authority.status == "ambiguous"
            else "unknown"
        )
        zh = request.locale == "zh" or (
            request.locale == "auto"
            and any("\u3400" <= char <= "\u9fff" for char in request.question)
        )
        style = "plain"
        for source in sources:
            if source.belief == "known" and (
                source.purpose == "presentation" or field_facet(source.field) == "style"
            ):
                text = source.value.casefold()
                if any(word in text for word in ("bullet", "列表", "项目符号")):
                    style = "bullets"
                elif any(word in text for word in ("concise", "简洁", "先结论")):
                    style = "concise"
        messages = {
            "known": ("以下是可追溯的已确认依据：", "Here is the attributable confirmed evidence:"),
            "partial": (
                "部分信息有依据，另有信息需要保留不确定性：",
                "Some information is confirmed; other evidence remains uncertain:",
            ),
            "unknown": (
                "没有足够的已确认依据来回答。",
                "I do not have sufficient confirmed evidence to answer.",
            ),
            "disputed": (
                "相关信息存在争议，不能当作确定事实：",
                "Relevant information is disputed, not established fact:",
            ),
            "inferred": (
                "相关信息只是推断，尚不能作为确定事实：",
                "Relevant information is inferred, not established fact:",
            ),
            "outdated": (
                "只找到了过期依据，不能作为当前事实：",
                "Only outdated evidence is available, not current fact:",
            ),
            "ambiguous": (
                "对象不明确，请提供实体 ID 或完整名称。",
                "The subject is ambiguous; specify an entity ID or full name.",
            ),
        }
        prefix = messages[status][0 if zh else 1]
        if authority.blocker == "ambiguous_time":
            prefix = (
                "时间范围不明确，请指定 since/until 或 as_of。"
                if zh
                else "The time range is ambiguous; specify since/until or as_of."
            )
        paths = {item.id: item.path for item in sources}
        # What a dated episode is, so its date can be read without opening the record.
        episodes = {item.path: item.value for item in sources if item.kind == "memory_value"}
        occurred = {item.id: item.occurred_at for item in sources}
        validity = {item.id: _validity(item, zh) for item in sources}
        lines = []
        # A blocked subject or time range keeps the ordinary request for clarification.
        described = retrieved.intent in accountability.ACCOUNTABILITY and authority.blocker is None
        if described:
            # Records are described by their source, history, state or controls.
            status, prefix, lines = accountability.compose(
                self.retriever, request, authority, accepted, zh
            )
        for item in [] if described else accepted:
            claim = item.claim
            label = (
                "来源原文"
                if zh and claim.kind == "document_excerpt"
                else "Source quotation"
                if claim.kind == "document_excerpt"
                else claim.field
            )
            state = f" [{claim.belief}]" if item.verdict == "uncertain" else ""
            path = paths[claim.evidence_id]
            what = (
                f" ({episodes[path]})"
                if claim.kind == "episode_time" and path in episodes
                # An episode listed by its value carries its declared date.
                else f" ({occurred[claim.evidence_id]})"
                if claim.kind == "memory_value" and occurred.get(claim.evidence_id)
                # A fact with a declared validity says since when, or until when, it holds.
                else validity[claim.evidence_id]
                if claim.kind == "memory_value"
                else ""
            )
            lines.append(f"{label}{state}: {claim.value}{what} [{path}]")
        # A "when" question that found its episode but no declared date says so.
        undated = sorted(
            {
                item.field
                for item in sources
                if item.kind == "memory_value"
                and item.purpose == "context"
                and "intent" in item.reasons
                and item.occurred_at is None
            }
            if retrieved.intent == "timeline" and not accepted
            else ()
        )
        if undated:
            lines.append(
                f"相符的记录没有声明发生时间，因此无法回答何时：{'、'.join(undated)}。"
                "请为它补上 occurred_at。"
                if zh
                else "A matching record has no declared date, so it cannot say when: "
                f"{', '.join(undated)}. Add occurred_at to it."
            )
        if authority.unlinked:
            shown = ", ".join(authority.unlinked[:_SHOWN_UNLINKED])
            more = len(authority.unlinked) - _SHOWN_UNLINKED
            if more > 0:
                shown += f" (+{more})"
            lines.append(
                f"另有 {len(authority.unlinked)} 条相符的已确认记录未关联到你，"
                f"因此没有使用：{shown}。"
                "请把它们关联到你的主人身份，或改用 identity.、profile.、goals.、projects.、"
                "decisions.、events. 开头的字段。"
                if zh
                else f"{len(authority.unlinked)} matching confirmed record(s) are not linked to "
                f"you, so they were not used: {shown}. Link them to your owner identity, or use "
                "a key that starts with identity., profile., goals., projects., decisions. or "
                "events."
            )
        answer = prefix + (
            "\n"
            + "\n".join(
                ("- " if style == "bullets" and not line.startswith(" ") else "") + line
                for line in lines
            )
            if lines
            else ""
        )
        chars = sum(len(context_record(item)) for item in sources) + max(0, len(sources) - 1) * 2
        trace = [
            *retrieved.trace,
            dict(
                stage="verify",
                outcome="blocked" if len(accepted) != len(checked) else "completed",
                count=len(accepted),
            ),
            dict(stage="compose", outcome="completed", count=len(accepted)),
        ]
        return PersonalAnswer(
            run_id="personal_" + uuid4().hex,
            intent=retrieved.intent,
            status=status,
            answer=answer,
            claims=accepted,
            evidence=sources,
            context_chars=chars,
            presentation=style,
            trace=trace,
            unlinked=authority.unlinked,
        )

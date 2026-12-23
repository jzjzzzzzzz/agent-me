"""Optional history-backed recall; a fresh, disposable index per answer."""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from time import perf_counter
from uuid import uuid4

from .audit import AuditLog
from .chat_recall import canonical_key, field_for_question
from .history import (
    Category,
    HistoryDecision,
    HistoryEvidence,
    HistoryUtility,
    Scorer,
    gate,
)
from .hybrid import HybridIndex
from .identity import IdentityStore
from .memory import MemoryInputError
from .memory_models import TemporalQuery
from .retrieval import PersonalRetriever, context_record, evidence
from .retrieval_models import AskRequest, PersonalAnswer, RetrievalResult


@dataclass(frozen=True)
class Experiment:
    """Local benchmark switches only. Never accept ablations from HTTP."""

    temporal: bool = True
    hybrid: bool = True
    utility: bool = True
    threshold: float = 0.45
    consolidate: bool = True


@dataclass(frozen=True)
class HistoryCandidate:
    record: dict
    category: Category
    relevance: float
    priority: int
    belief: str
    sensitivity: str
    slot: str


def empty(status="unknown"):
    return RetrievalResult(
        intent="recall", status=status, evidence=[], entities=[], context_chars=0, trace=[]
    )


def category(item, project):
    if project and item["entity_id"] == project:
        return "project"
    return {"decision": "decisions", "event": "episodic"}.get(item["kind"], "profile")


def preference_slot(key, situation):
    # Example: preferences.language@apcs. Situation qualifiers never match by accident.
    base, sep, scope = canonical_key(key).partition("@")
    return (base, int(bool(sep))) if not sep or scope == (situation or "").casefold() else ("", 0)


def choose(
    candidates: list[HistoryCandidate], req: AskRequest, config: Experiment, excluded: Counter
):
    buckets = defaultdict(list)
    for c in candidates:
        r = c.record
        if c.belief != "known":
            excluded[c.belief] += 1
            continue
        if r["confidence"] is not None and r["confidence"] < max(
            req.minimum_confidence or 0, config.threshold
        ):
            excluded["low_confidence"] += 1
            continue
        if req.minimum_confidence is not None and r["confidence"] is None:
            excluded["unscored"] += 1
            continue
        if config.utility and c.relevance < 0.5:
            excluded["irrelevant"] += 1
            continue
        key = c.slot if r["kind"] in ("preference", "fact") else r["id"]
        buckets[(r["kind"], key)].append(c)
    selected = []
    for group in buckets.values():
        level = max(x.priority for x in group)
        best = [x for x in group if x.priority == level]
        excluded["shadowed"] += len(group) - len(best)
        if len({canonical_key(x.record["content"]) for x in best}) > 1:
            excluded["conflict"] += len(best)
            continue
        selected.extend(best)
    return selected


class HistoryRun:
    def __init__(
        self,
        base: PersonalRetriever,
        request: AskRequest,
        config=Experiment(),
        model: Scorer | None = None,
    ):
        self.base = base
        self.options = request.history
        self.config = config
        self.trace = gate(
            request.question,
            self.options,
            scoped=bool(request.entity_id or request.entity_alias),
            dated=bool(request.as_of or request.known_at),
            model=model,
        )
        self.index = HybridIndex()
        self.elapsed = 0.0
        self.ranked = []
        self.project = request.entity_id
        self.alias = request.entity_alias
        self.question = request.question

    def retrieve(self, request: AskRequest) -> RetrievalResult:
        if not self.trace.categories:
            return empty("ambiguous" if self.trace.utility.clarification else "unknown")
        start = perf_counter()
        if self.options.policy == "existing":
            result = self.base.retrieve(request.model_copy(update={"history": None}))
            self.ranked = [x.path for x in result.evidence]
            self.trace = self.trace.model_copy(
                update={"utility": HistoryUtility(influence=bool(result.evidence))}
            )
        else:
            result = self._select(request)
        self.elapsed += (perf_counter() - start) * 1000
        self.trace = self.trace.model_copy(
            update={"retrieved": True, "retrieval_ms": round(self.elapsed, 4)}
        )
        return result

    def _select(self, req):
        if req.since or req.until:
            raise MemoryInputError("Use a point in time for adaptive history")
        store = self.base.store
        if self.alias:
            subject = IdentityStore(store).resolve(
                self.alias, kind="project", allow_sensitive=req.allow_sensitive
            )
            if subject["status"] != "resolved" or (
                self.project and self.project != subject["matches"][0]["id"]
            ):
                self.ranked = []
                self.index.rows.clear()
                self.trace = self.trace.model_copy(
                    update={"selected": (), "utility": HistoryUtility(clarification=True)}
                )
                return empty("ambiguous")
            self.project = subject["matches"][0]["id"]
        kinds = set()
        for group in self.trace.categories:
            kinds.update(
                {
                    "profile": ("preference", "fact"),
                    "episodic": ("event",),
                    "project": ("preference", "fact", "event", "decision"),
                    "decisions": ("decision",),
                }[group]
            )
        rows = store.select(
            TemporalQuery(
                as_of=req.as_of,
                known_at=req.known_at,
                entity_id=self.project,
                allow_sensitive=req.allow_sensitive,
                include_uncertain=True,
            ),
            chat_scope=True,
            adaptive_kinds=tuple(sorted(kinds)),
        )
        field = field_for_question(req.question)
        slot = canonical_key(self.options.preference_key or "")
        excluded = Counter()
        prepared = {}
        documents = {}
        for row in rows:
            r = row["record"]
            # A project search may fall back to owner profile defaults, not to
            # unrelated unscoped episodes or choices.
            if category(r, self.project) not in self.trace.categories:
                continue
            if r["key"].startswith("decisions.v3."):
                continue  # use the typed ranking path, not unstructured JSON
            key = canonical_key(r["key"])
            bonus = 0
            if r["kind"] == "preference":
                key, bonus = preference_slot(key, self.options.situation)
                if not key:
                    continue
            if slot and (r["kind"] != "preference" or key != slot):
                continue
            belief = row["effective_belief"]
            if belief == "unknown":
                continue
            if not self.config.temporal and belief == "outdated" and r["belief"] == "known":
                belief = "known"
            if not slot and field and (key not in field.keys or field.kind != r["kind"]):
                continue
            level = 2 * int(bool(self.project and r["entity_id"] == self.project)) + bonus
            prepared[r["id"]] = (r, key, level, belief, row["effective_sensitivity"])
            documents[r["id"]] = (r["revision"], key + " " + r["content"])
        ranked = self.index.rank(
            req.question, documents, store, hybrid=self.config.hybrid, exact=bool(slot or field)
        )
        candidates = []
        for identity, score in ranked:
            r, key, level, belief, sensitivity = prepared[identity]
            candidates.append(
                HistoryCandidate(
                    r,
                    category(r, self.project),
                    score,
                    level,
                    belief,
                    sensitivity,
                    field.name if field and not slot else key,
                )
            )
        self.ranked = [f"memory/{c.record['id']}@{c.record['revision']}" for c in candidates]
        selected = choose(candidates, req, self.config, excluded)
        evidence_list = []
        meta = []
        chars = 0
        seen = set()
        conflict = bool(excluded["conflict"] or excluded["disputed"])
        if conflict:
            selected = []
        for c in selected:
            r = c.record
            fingerprint = (c.slot, canonical_key(r["content"]))
            if self.config.consolidate and fingerprint in seen:
                excluded["duplicate"] += 1
                continue
            seen.add(fingerprint)
            item = evidence(
                kind="memory_value",
                path=f"memory/{r['id']}@{r['revision']}",
                field=r["key"],
                value=r["content"],
                entity_id=r["entity_id"],
                source=r["source"],
                sensitivity=c.sensitivity,
                revision=r["revision"],
                belief="known",
                confidence=r["confidence"],
                observed_at=r["updated_at"],
                occurred_at=r["occurred_at"],
                valid_from=r["valid_from"],
                valid_until=r["valid_until"],
                score=c.relevance,
                reasons=["field" if field or slot else "lexical"],
            )
            extra = len(context_record(item)) + (2 if chars else 0)
            if extra + chars > req.max_context_chars or len(meta) >= req.limit:
                excluded["budget"] += 1
                continue
            chars += extra
            evidence_list.append(item)
            meta.append(
                HistoryEvidence(
                    category=c.category,
                    rank=len(meta) + 1,
                    relevance=c.relevance,
                    confidence=r["confidence"],
                )
            )
        utility = HistoryUtility(
            influence=bool(meta),
            conflict=conflict,
            clarification=conflict,
            excluded=dict(+excluded),
        )
        self.trace = self.trace.model_copy(update={"selected": tuple(meta), "utility": utility})
        return RetrievalResult(
            intent="recall",
            status="known" if meta else "disputed" if conflict else "unknown",
            evidence=evidence_list,
            entities=[],
            context_chars=chars,
            trace=[
                dict(stage="retrieve", outcome="completed", count=len(candidates)),
                dict(stage="budget", outcome="completed", count=len(meta)),
            ],
        )

    def answer(self, req):
        from .personal_agent import PersonalAgent

        original = req.model_copy(update={"history": None})
        zh = req.locale == "zh" or (
            req.locale == "auto" and re.search(r"[\u3400-\u9fff]", req.question)
        )
        if not self.trace.categories:
            if self.trace.utility.clarification:
                msg = (
                    "请明确指的是哪个项目或哪次经历。"
                    if zh
                    else "Which project or earlier event do you mean?"
                )
            elif self.trace.decision == HistoryDecision.SESSION_ONLY:
                msg = ("仅本次使用：" if zh else "For this request only: ") + (
                    self.options.instruction or req.question
                )
            else:
                msg = "未查询个人记忆。" if zh else "No personal history consulted."
            return PersonalAnswer(
                run_id="personal_" + uuid4().hex,
                answer=msg,
                intent="recall",
                status="ambiguous" if self.trace.utility.clarification else "unknown",
                claims=[],
                evidence=[],
                trace=[],
                context_chars=0,
                presentation="plain",
                history_trace=self.trace,
            )
        result = PersonalAgent(self).ask(original)
        if self.options.policy == "existing":
            self.trace = self.trace.model_copy(
                update={"utility": HistoryUtility(influence=bool(result.claims))}
            )
        else:
            AuditLog(self.base.store).record(
                "adaptive.ask", counts={"evidence": len(result.evidence)}
            )
            if self.trace.utility.conflict:
                result = result.model_copy(
                    update={
                        "status": "disputed",
                        "answer": "依据存在冲突，请先确认哪条适用。"
                        if zh
                        else "Conflicting evidence. Which value applies?",
                    }
                )
            elif len(result.evidence) != len(self.trace.selected):
                self.trace = self.trace.model_copy(
                    update={
                        "selected": (),
                        "utility": HistoryUtility(
                            influence=bool(result.evidence), excluded={"changed": 1}
                        ),
                    }
                )
        return result.model_copy(update={"history_trace": self.trace})


def adaptive_retrieve(base: PersonalRetriever, request: AskRequest) -> RetrievalResult:
    return HistoryRun(base, request).retrieve(request)


def adaptive_answer(base: PersonalRetriever, request: AskRequest) -> PersonalAnswer:
    return HistoryRun(base, request).answer(request)

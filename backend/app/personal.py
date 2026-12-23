"""Opt-in, token-protected single-owner memory. Never used by public chat routes."""

from __future__ import annotations

import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.concurrency import run_in_threadpool

from .accountability import ACCOUNTABILITY
from .agency import Agency
from .agency_models import (
    ActionEvent,
    ActionPlan,
    ApprovalInput,
    NoteRecord,
    PermissionInput,
    PermissionUpdate,
    TaskRecord,
    ToolInvocation,
    ToolName,
    ToolPermission,
)
from .agent_runtime import AgentIntent, AgentOutcome, AgentRuntime, KnowledgeIntent
from .audit import AuditLog
from .chat_memory import ChatCapture, TurnCapture, propose
from .chat_recall import ChatMemoryMatch, field_for_question
from .config import Settings, get_settings
from .consolidation import ConsolidationManager
from .disclosure import DisclosureManager, target_id
from .equivalence import EquivalenceManager
from .erasure import ReviewedErasure
from .erasure_models import (
    ErasureApproval,
    ErasureCatalogue,
    ErasurePreview,
    ErasureRequest,
    ErasureResult,
)
from .governance import GovernanceState, LearningGovernance, RetentionApproval, RetentionReview
from .history import HistoryRequest
from .identity import IdentityStore
from .knowledge import Document, KnowledgeBase, Match
from .learning import LearningPipeline
from .learning_policy import LearningPolicyManager
from .memory import Store
from .memory_models import (
    CandidateOrigin,
    Confirm,
    ConsolidationFilter,
    ConsolidationPlan,
    DeleteMemory,
    EditEntry,
    EntityInput,
    EntityRecord,
    EntityResolution,
    EntityRevision,
    Entry,
    IdentityContext,
    IdentityDelete,
    IdentityDeletePreview,
    IngestionInput,
    IngestionRun,
    LearningPolicy,
    LearningSettings,
    MemoryExport,
    MemoryMutation,
    MemoryRecord,
    MemoryRevision,
    RegisteredSource,
    RelationshipInput,
    RelationshipRecord,
    RelationshipRevision,
    ResolveEntity,
    RestoreMemory,
    RetentionPlan,
    RetentionPolicy,
    RetentionPreview,
    RetentionSettings,
    SelectedMemory,
    SourceInput,
    StoredTurn,
    TemporalQuery,
    valid_unicode,
)
from .owner_control import OwnerControl
from .owner_models import (
    ActionDelete,
    AuditEvent,
    DisclosurePolicy,
    DisclosureSettings,
    EquivalencePolicy,
    EquivalenceSettings,
    ImportArchive,
    ImportDestination,
    ImportPreview,
    ImportResult,
    QuestionTerms,
    RevisionDelete,
    SourceDelete,
    SuggestionRequest,
    SuggestionReview,
    WorkspacePurge,
)
from .personal_agent import ClaimVerifier, PersonalAgent
from .portability import MAX_IMPORT_BYTES, PortableMemory
from .provider import context_matches, extractive_answer, generate_answer
from .retention import RetentionManager
from .retrieval import PersonalRetriever, route_intent
from .retrieval_models import (
    AskRequest,
    PersonalAnswer,
    RetrievalResult,
    VerifiedClaim,
    VerifyRequest,
)
from .semantic_learning import ingest_semantic, review_semantic
from .semantic_models import SemanticIngestion
from .suggestion import SuggestionManager, question_terms, suggest

router = APIRouter(prefix="/api/v1/personal", tags=["private twin"])


class PersonalChat(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=8000)
    allow_sensitive: bool = Field(default=False, strict=True)
    allow_provider: bool = Field(default=False, strict=True)
    history: HistoryRequest | None = None
    suggest_memory: bool = Field(default=False, strict=True)
    use_memory: bool = Field(default=True, strict=True)
    project_id: str | None = Field(default=None, min_length=1, max_length=100)
    _unicode = field_validator("question")(valid_unicode)


class SourceReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approved: bool = Field(strict=True)
    expected_revision: int | None = Field(default=None, ge=1, strict=True)


class IdentityReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=1, strict=True)


EndpointRevisions = dict[
    Annotated[str, Field(min_length=1, max_length=100)],
    Annotated[int, Field(ge=1, strict=True)],
]


class RelationshipReview(IdentityReview):
    expected_entity_revisions: EndpointRevisions | None = Field(default=None, max_length=2)


class CreateRelationship(RelationshipInput):
    expected_evidence_revision: int | None = Field(default=None, ge=1, strict=True)
    expected_entity_revisions: EndpointRevisions | None = Field(default=None, max_length=2)


class CreateEntity(EntityInput):
    distinct: bool = Field(default=False, strict=True)


class EditEntity(EntityInput):
    expected_revision: int = Field(ge=1, strict=True)


class ConfigureRetention(IdentityReview):
    policy: RetentionPolicy
    expected_owner_id: str | None = Field(default=None, min_length=1, max_length=100)


class ConfigureLearning(IdentityReview):
    policy: LearningPolicy
    expected_owner_id: str | None = Field(default=None, min_length=1, max_length=100)


class GovernanceConsolidationFilter(ConsolidationFilter):
    expected_owner_id: str | None = Field(default=None, min_length=1, max_length=100)


class ConfigureDisclosure(IdentityReview):
    policy: DisclosurePolicy


class ConfigureEquivalents(IdentityReview):
    policy: EquivalencePolicy


class ReviewedDigest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class ImportPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    snapshot: dict = Field(max_length=40)
    expected_destination_owner_id: str | None = Field(default=None, min_length=1, max_length=100)


class ImportApproval(ImportPayload):
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")


class OwnerBinding(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entity_id: str | None = Field(default=None, min_length=1, max_length=100)
    expected_owner_entity_id: str | None = Field(default=None, min_length=1, max_length=100)
    expected_entity_revision: int | None = Field(default=None, ge=1, strict=True)


def personal_retriever(db: Store, config: Settings, *, unbound_is_owner: bool = False):
    options = dict(
        max_document_bytes=config.max_document_bytes,
        max_documents=config.max_knowledge_documents,
        max_corpus_bytes=config.max_knowledge_bytes,
    )
    return PersonalRetriever(
        db,
        documents={
            "public": KnowledgeBase(config.knowledge_dir, **options),
            "private": KnowledgeBase(str(db.root / "knowledge"), **options),
        },
        unbound_is_owner=unbound_is_owner,
    )


def bounded_request(payload: AskRequest, config: Settings):
    if len(payload.question) > config.max_question_chars:
        raise HTTPException(413, "Question exceeds configured limit")
    return payload.model_copy(
        update={"max_context_chars": min(payload.max_context_chars, config.max_context_chars)}
    )


_SHOWN_CHAT_RECORDS = 5
_NO_PRIVATE_ANSWER = (
    "I could not find a grounded answer in your confirmed memories or the configured "
    "knowledge files."
)


def _memory_lines(matches, *, state=False):
    """One line for each memory record: key, value, and its declared date or state."""
    lines = []
    for match in matches[:_SHOWN_CHAT_RECORDS]:
        key = match.document.title
        label = f"{key} [{match.belief}]" if state else key
        dated = f" ({match.occurred_at})" if match.occurred_at else ""
        lines.append(f"{label}: {match.excerpt[len(key) + 2 :]}{dated}")
    if len(matches) > _SHOWN_CHAT_RECORDS:
        lines.append(f"(+{len(matches) - _SHOWN_CHAT_RECORDS})")
    return lines


class _RelationshipsOnly:
    """Personal retrieval as chat may state it: reviewed relationships and the owner's records.

    Chat reads records about the owner and the selected project only; a record about
    someone else that also matches the question must not ride along with a relationship.
    """

    def __init__(self, retriever):
        self.retriever = retriever

    def retrieve(self, request):
        found = self.retriever.retrieve(request)
        owner = self.retriever.identity.owner()["entity_id"]
        kept = [
            item
            for item in found.evidence
            if item.kind == "relationship"
            or item.purpose == "presentation"
            or item.entity_id in (None, owner)
        ]
        return found.model_copy(update={"evidence": kept})


def _has_relationships(db):
    return any(item["status"] == "confirmed" for item in IdentityStore(db).relationships())


def _local_answer(matches, *, use_memory):
    """The best excerpt; every matching memory record when a record is the best match."""
    if matches and isinstance(matches[0], ChatMemoryMatch):
        return "\n".join(
            _memory_lines([match for match in matches if isinstance(match, ChatMemoryMatch)])
        )
    return extractive_answer(matches) if matches or not use_memory else _NO_PRIVATE_ANSWER


def _uncertain_answer(doubted, matches, question):
    """Say that what matches is not established fact, instead of that nothing matches."""
    zh = any("\u3400" <= char <= "\u9fff" for char in question)
    lines = _memory_lines(doubted, state=True)
    if matches:
        lead = (
            "以下相符的记录不是确定事实，因此没有使用："
            if zh
            else "Not used, because it is not established fact:"
        )
        return "\n".join([_local_answer(matches, use_memory=True), "", lead, *lines])
    lead = (
        "没有已确认的答案。相符的记录不是确定事实："
        if zh
        else "I have no confirmed answer. What matches is not established fact:"
    )
    return "\n".join([lead, *lines])


def authorize(
    config: Settings = Depends(get_settings), authorization: str = Header(default="")
) -> Settings:
    if not config.personal_enabled:
        raise HTTPException(404, "Personal mode is disabled")
    expected = f"Bearer {config.personal_token}"
    if len(config.personal_token) < 32 or not secrets.compare_digest(
        authorization.encode("utf-8"), expected.encode("utf-8")
    ):
        raise HTTPException(401, "Private workspace token required")
    return config


def store(request: Request, config: Settings = Depends(authorize)) -> Store:
    db = Store(config.personal_data_dir)
    request.state.personal_store = db
    return db


@router.get("/disclosure/policy", response_model=DisclosureSettings)
def disclosure_policy(db: Store = Depends(store)):
    return DisclosureManager(db).settings()


@router.get("/disclosure/target")
def disclosure_target(config: Settings = Depends(authorize), db: Store = Depends(store)):
    configured = config.provider_state == "openai-compatible"
    return {
        "configured": configured,
        "target_id": target_id(config.llm_base_url, config.llm_model) if configured else None,
    }


@router.post("/disclosure/policy", response_model=DisclosureSettings)
def configure_disclosure(
    payload: ConfigureDisclosure, config: Settings = Depends(authorize), db: Store = Depends(store)
):
    if payload.policy.enabled and (
        config.provider_state != "openai-compatible"
        or payload.policy.target_id != target_id(config.llm_base_url, config.llm_model)
    ):
        from .memory import MemoryPermissionDenied

        raise MemoryPermissionDenied(
            "Disclosure must name the currently configured provider target"
        )
    return DisclosureManager(db).configure(payload.policy, payload.expected_revision)


@router.get("/audit", response_model=list[AuditEvent])
def audit_events(limit: int = 100, db: Store = Depends(store)):
    return AuditLog(db).events(limit)


@router.post("/audit/clear")
def clear_audit(db: Store = Depends(store)):
    return AuditLog(db).clear()


@router.post("/portability/preview", response_model=ImportPreview)
def preview_import(payload: ImportPayload, db: Store = Depends(store)):
    return PortableMemory(db).preview(
        payload.snapshot, expected_destination_owner_id=payload.expected_destination_owner_id
    )


@router.get("/portability/state", response_model=ImportDestination)
def import_destination(config: Settings = Depends(authorize), db: Store = Depends(store)):
    return {
        **PortableMemory(db).destination(),
        "max_snapshot_bytes": MAX_IMPORT_BYTES,
        "max_request_body_bytes": config.max_request_body_bytes,
    }


@router.post("/portability/import", response_model=ImportResult)
def import_snapshot(payload: ImportApproval, db: Store = Depends(store)):
    return PortableMemory(db).apply(
        payload.snapshot,
        payload.digest,
        expected_destination_owner_id=payload.expected_destination_owner_id,
    )


@router.get("/portability/archives", response_model=list[ImportArchive])
def import_archives(db: Store = Depends(store)):
    return OwnerControl(db).archives()


@router.post("/portability/archives/{archive_id}/delete")
def delete_import_archive(archive_id: str, db: Store = Depends(store)):
    return OwnerControl(db).delete_archive(archive_id)


@router.post("/tasks/{item_id}/delete")
def delete_task(item_id: str, payload: RevisionDelete, db: Store = Depends(store)):
    return OwnerControl(db).delete_output("tasks", item_id, payload.expected_revision)


@router.post("/owner/erasure/preview", response_model=ErasurePreview)
def preview_erasure(payload: ErasureRequest, db: Store = Depends(store)):
    return ReviewedErasure(db).preview(payload)


@router.get("/owner/erasure/catalogue", response_model=ErasureCatalogue)
def erasure_catalogue(db: Store = Depends(store)):
    return ReviewedErasure(db).catalogue()


@router.post("/owner/erasure/apply", response_model=ErasureResult)
def apply_erasure(payload: ErasureApproval, db: Store = Depends(store)):
    return ReviewedErasure(db).apply(payload)


@router.post("/notes/{item_id}/delete")
def delete_note(item_id: str, payload: RevisionDelete, db: Store = Depends(store)):
    return OwnerControl(db).delete_output("notes", item_id, payload.expected_revision)


@router.post("/actions/{item_id}/delete")
def delete_action(item_id: str, payload: ActionDelete, db: Store = Depends(store)):
    return OwnerControl(db).delete_action(item_id, **payload.model_dump())


@router.post("/sources/{source_id}/delete")
def delete_source(source_id: str, payload: SourceDelete, db: Store = Depends(store)):
    return OwnerControl(db).delete_source(source_id, **payload.model_dump())


@router.post("/workspace/purge")
def purge_workspace(payload: WorkspacePurge, db: Store = Depends(store)):
    return OwnerControl(db).purge(payload)


@router.get("/learning/policy", response_model=LearningSettings)
def learning_policy(db: Store = Depends(store)):
    return LearningPolicyManager(db).settings()


@router.post("/learning/policy", response_model=LearningSettings)
def configure_learning(payload: ConfigureLearning, db: Store = Depends(store)):
    return LearningPolicyManager(db).configure(
        payload.policy, payload.expected_revision, expected_owner_id=payload.expected_owner_id
    )


@router.get("/retrieval/equivalents", response_model=EquivalenceSettings)
def term_equivalents(db: Store = Depends(store)):
    return EquivalenceManager(db).settings()


@router.post("/retrieval/equivalents", response_model=EquivalenceSettings)
def configure_term_equivalents(payload: ConfigureEquivalents, db: Store = Depends(store)):
    return EquivalenceManager(db).configure(payload.policy, payload.expected_revision)


@router.get("/retrieval/equivalents/suggestions")
def term_suggestions(config: Settings = Depends(authorize), db: Store = Depends(store)):
    return SuggestionManager(db).describe(config)


@router.post("/retrieval/equivalents/suggestions/terms")
def suggestion_terms(payload: QuestionTerms, _: Settings = Depends(authorize)):
    """The words of a question that could be sent. Local: nothing leaves the machine."""
    return {"terms": question_terms(payload.question)}


@router.post("/retrieval/equivalents/suggestions")
async def suggest_term_equivalents(
    payload: SuggestionRequest,
    config: Settings = Depends(authorize),
    db: Store = Depends(store),
):
    return await suggest(db, payload, config)


@router.post("/retrieval/equivalents/suggestions/review")
def review_term_suggestions(payload: SuggestionReview, db: Store = Depends(store)):
    return SuggestionManager(db).review(payload)


@router.get("/learning/governance", response_model=GovernanceState)
def learning_governance(db: Store = Depends(store)):
    return LearningGovernance(db).state()


@router.post("/consolidation/preview", response_model=ConsolidationPlan)
def preview_consolidation(
    payload: GovernanceConsolidationFilter = GovernanceConsolidationFilter(),
    db: Store = Depends(store),
):
    return ConsolidationManager(db).preview(
        ConsolidationFilter.model_validate(payload.model_dump(exclude={"expected_owner_id"})),
        expected_owner_id=payload.expected_owner_id,
    )


@router.get("/consolidation/plans", response_model=list[ConsolidationPlan])
def consolidation_plans(db: Store = Depends(store)):
    return ConsolidationManager(db).plans()


@router.post("/consolidation/{plan_id}/apply", response_model=ConsolidationPlan)
def apply_consolidation(plan_id: str, payload: ReviewedDigest, db: Store = Depends(store)):
    return ConsolidationManager(db).apply(plan_id, payload.digest)


@router.post("/agent", response_model=AgentOutcome)
def route_agent(
    payload: AgentIntent, config: Settings = Depends(authorize), db: Store = Depends(store)
):
    if isinstance(payload.intent, KnowledgeIntent):
        payload = AgentIntent(
            intent=KnowledgeIntent(
                kind="ask", request=bounded_request(payload.intent.request, config)
            )
        )
    return AgentRuntime(personal_retriever(db, config)).route(payload)


@router.get("/tools/permissions", response_model=list[ToolPermission])
def tool_permissions(db: Store = Depends(store)):
    return Agency(db).permissions()


@router.post("/tools/permissions/{name}", response_model=ToolPermission)
def configure_tool(name: ToolName, payload: PermissionUpdate, db: Store = Depends(store)):
    return Agency(db).configure(
        name,
        PermissionInput.model_validate(
            payload.model_dump(exclude={"expected_revision", "expected_owner_id"})
        ),
        payload.expected_revision,
        expected_owner_id=payload.expected_owner_id,
    )


@router.get("/actions", response_model=list[ActionPlan])
def action_plans(db: Store = Depends(store)):
    return Agency(db).plans()


@router.post("/actions", response_model=ActionPlan)
def create_action(payload: ToolInvocation, db: Store = Depends(store)):
    return Agency(db).plan(payload)


@router.post("/actions/{plan_id}/approve", response_model=ActionPlan)
def approve_action(plan_id: str, payload: ApprovalInput, db: Store = Depends(store)):
    return Agency(db).approve(plan_id, payload.expected_revision, payload.digest)


@router.post("/actions/{plan_id}/execute", response_model=ActionPlan)
def execute_action(plan_id: str, db: Store = Depends(store)):
    return Agency(db).execute(plan_id)


@router.post("/actions/{plan_id}/rollback", response_model=ActionPlan)
def rollback_action(plan_id: str, db: Store = Depends(store)):
    return Agency(db).rollback(plan_id)


@router.post("/actions/{plan_id}/cancel", response_model=ActionPlan)
def cancel_action(plan_id: str, db: Store = Depends(store)):
    return Agency(db).cancel(plan_id)


@router.get("/actions/{plan_id}/events", response_model=list[ActionEvent])
def action_events(plan_id: str, db: Store = Depends(store)):
    return Agency(db).events(plan_id)


@router.get("/tasks", response_model=list[TaskRecord])
def list_tasks(db: Store = Depends(store)):
    return Agency(db).tasks()


@router.get("/notes", response_model=list[NoteRecord])
def list_notes(db: Store = Depends(store)):
    return Agency(db).notes()


@router.post("/ask", response_model=PersonalAnswer)
def ask_personal(
    payload: AskRequest, config: Settings = Depends(authorize), db: Store = Depends(store)
):
    return PersonalAgent(personal_retriever(db, config)).ask(bounded_request(payload, config))


@router.post("/retrieve", response_model=RetrievalResult)
def retrieve_personal(
    payload: AskRequest, config: Settings = Depends(authorize), db: Store = Depends(store)
):
    return personal_retriever(db, config).retrieve(bounded_request(payload, config))


@router.post("/verify", response_model=list[VerifiedClaim])
def verify_personal(
    payload: VerifyRequest, config: Settings = Depends(authorize), db: Store = Depends(store)
):
    return ClaimVerifier(personal_retriever(db, config)).verify(
        bounded_request(payload.request, config), payload.claims
    )


@router.get("/identity/owner")
def owner_identity(db: Store = Depends(store)):
    return IdentityStore(db).owner()


@router.post("/identity/owner")
def bind_owner_identity(payload: OwnerBinding, db: Store = Depends(store)):
    return IdentityStore(db).bind_owner(
        payload.entity_id,
        **payload.model_dump(exclude={"entity_id"}, exclude_unset=True),
    )


@router.get("/entries", response_model=list[MemoryRecord])
def entries(include_superseded: bool = False, db: Store = Depends(store)):
    # Existing clients remain an active-memory view. Archives are an explicit opt-in.
    return db.entries(include_superseded=include_superseded)


@router.post("/entries", response_model=MemoryRecord)
def add(payload: Entry, db: Store = Depends(store)):
    return db.add(payload)


@router.get("/entries/{entry_id}/history", response_model=list[MemoryRevision])
def memory_history(entry_id: str, db: Store = Depends(store)):
    return db.revisions(entry_id)


@router.get("/entries/{entry_id}/origins", response_model=list[CandidateOrigin])
def memory_origins(entry_id: str, db: Store = Depends(store)):
    return LearningPipeline(db).origins(entry_id)


@router.post("/memory/select", response_model=list[SelectedMemory])
def select_memory(payload: TemporalQuery, db: Store = Depends(store)):
    return db.select(payload)


@router.get("/identity/entities", response_model=list[EntityRecord])
def list_entities(db: Store = Depends(store)):
    return IdentityStore(db).entities()


@router.post("/identity/entities", response_model=EntityRecord)
def create_entity(payload: CreateEntity, db: Store = Depends(store)):
    return IdentityStore(db).add(
        EntityInput.model_validate(payload.model_dump(exclude={"distinct"})),
        distinct=payload.distinct,
    )


@router.post("/identity/entities/{entity_id}/edit", response_model=EntityRecord)
def edit_entity(entity_id: str, payload: EditEntity, db: Store = Depends(store)):
    return IdentityStore(db).edit(
        entity_id,
        EntityInput.model_validate(
            payload.model_dump(exclude={"expected_revision"}, exclude_unset=True)
        ),
        payload.expected_revision,
    )


@router.post("/identity/entities/{entity_id}/confirm", response_model=EntityRecord)
def confirm_entity(entity_id: str, payload: IdentityReview, db: Store = Depends(store)):
    return IdentityStore(db).confirm(entity_id, payload.expected_revision)


@router.get("/identity/entities/{entity_id}/history", response_model=list[EntityRevision])
def entity_history(entity_id: str, db: Store = Depends(store)):
    return IdentityStore(db).history(entity_id)


@router.post("/identity/entities/{entity_id}/delete")
def delete_entity(
    entity_id: str, payload: IdentityDelete = IdentityDelete(), db: Store = Depends(store)
):
    return IdentityStore(db).delete(entity_id, **payload.model_dump())


@router.get("/identity/entities/{entity_id}/delete-preview", response_model=IdentityDeletePreview)
def preview_delete_entity(entity_id: str, db: Store = Depends(store)):
    return IdentityStore(db).preview_delete(entity_id)


@router.post("/identity/resolve", response_model=EntityResolution)
def resolve_entity(payload: ResolveEntity, db: Store = Depends(store)):
    return IdentityStore(db).resolve(
        payload.name, kind=payload.kind, allow_sensitive=payload.allow_sensitive
    )


@router.get("/identity/entities/{entity_id}/neighbours", response_model=IdentityContext)
def entity_neighbours(entity_id: str, allow_sensitive: bool = False, db: Store = Depends(store)):
    return IdentityStore(db).neighbours(entity_id, allow_sensitive=allow_sensitive)


@router.get("/identity/relationships", response_model=list[RelationshipRecord])
def list_relationships(db: Store = Depends(store)):
    return IdentityStore(db).relationships()


@router.post("/identity/relationships", response_model=RelationshipRecord)
def create_relationship(payload: CreateRelationship, db: Store = Depends(store)):
    review_fields = {"expected_evidence_revision", "expected_entity_revisions"}
    return IdentityStore(db).relate(
        RelationshipInput.model_validate(payload.model_dump(exclude=review_fields)),
        **payload.model_dump(include=review_fields),
    )


@router.post("/identity/relationships/{relation_id}/confirm", response_model=RelationshipRecord)
def confirm_relationship(relation_id: str, payload: RelationshipReview, db: Store = Depends(store)):
    return IdentityStore(db).confirm(relation_id, relationship=True, **payload.model_dump())


@router.get(
    "/identity/relationships/{relation_id}/history", response_model=list[RelationshipRevision]
)
def relationship_history(relation_id: str, db: Store = Depends(store)):
    return IdentityStore(db).history(relation_id, relationship=True)


@router.post("/identity/relationships/{relation_id}/delete")
def delete_relationship(
    relation_id: str, payload: IdentityDelete = IdentityDelete(), db: Store = Depends(store)
):
    return IdentityStore(db).delete(relation_id, relationship=True, **payload.model_dump())


@router.get(
    "/identity/relationships/{relation_id}/delete-preview", response_model=IdentityDeletePreview
)
def preview_delete_relationship(relation_id: str, db: Store = Depends(store)):
    return IdentityStore(db).preview_delete(relation_id, relationship=True)


@router.get("/retention/policy", response_model=RetentionSettings)
def retention_policy(db: Store = Depends(store)):
    return RetentionManager(db).settings()


@router.post("/retention/policy", response_model=RetentionSettings)
def configure_retention(payload: ConfigureRetention, db: Store = Depends(store)):
    return RetentionManager(db).configure(
        payload.policy, payload.expected_revision, expected_owner_id=payload.expected_owner_id
    )


@router.post("/retention/preview", response_model=RetentionPlan)
def preview_retention(payload: RetentionPreview, db: Store = Depends(store)):
    return RetentionManager(db).preview(
        as_of=payload.as_of, expected_owner_id=payload.expected_owner_id
    )


@router.get("/retention/plans/{plan_id}/review", response_model=RetentionReview)
def review_retention(plan_id: str, db: Store = Depends(store)):
    return LearningGovernance(db).review_retention(plan_id)


@router.post("/retention/plans/{plan_id}/apply-reviewed", response_model=RetentionPlan)
def apply_reviewed_retention(plan_id: str, payload: RetentionApproval, db: Store = Depends(store)):
    return LearningGovernance(db).apply_retention(plan_id, payload)


@router.get("/retention/plans", response_model=list[RetentionPlan])
def retention_plans(db: Store = Depends(store)):
    return RetentionManager(db).plans()


@router.post("/retention/plans/{plan_id}/apply", response_model=RetentionPlan)
def apply_retention(plan_id: str, db: Store = Depends(store)):
    return RetentionManager(db).apply(plan_id)


@router.get("/learning/sources", response_model=list[RegisteredSource])
def learning_sources(db: Store = Depends(store)):
    return LearningPipeline(db).sources()


@router.post("/learning/sources", response_model=RegisteredSource)
def register_source(payload: SourceInput, db: Store = Depends(store)):
    return LearningPipeline(db).register(payload)


@router.post("/learning/sources/{source_id}/review", response_model=RegisteredSource)
def review_source(source_id: str, payload: SourceReview, db: Store = Depends(store)):
    return LearningPipeline(db).approve(
        source_id, approved=payload.approved, expected_revision=payload.expected_revision
    )


@router.post("/learning/sources/{source_id}/ingest", response_model=IngestionRun)
def ingest_source(source_id: str, payload: IngestionInput, db: Store = Depends(store)):
    return LearningPipeline(db).ingest(source_id, payload)


@router.get("/learning/sources/{source_id}/semantic-review")
def semantic_review(
    source_id: str, config: Settings = Depends(authorize), db: Store = Depends(store)
):
    return review_semantic(db, source_id, config)


@router.post("/learning/sources/{source_id}/ingest-semantic", response_model=IngestionRun)
async def semantic_ingestion(
    source_id: str,
    payload: SemanticIngestion,
    config: Settings = Depends(authorize),
    db: Store = Depends(store),
):
    return await ingest_semantic(db, source_id, payload, config)


@router.get("/learning/runs", response_model=list[IngestionRun])
def learning_runs(db: Store = Depends(store)):
    return LearningPipeline(db).runs()


@router.post("/entries/{entry_id}/restore", response_model=MemoryRecord)
def restore(entry_id: str, payload: RestoreMemory, db: Store = Depends(store)):
    return db.restore(entry_id, payload.revision, payload.expected_revision)


@router.post("/entries/{entry_id}/edit", response_model=MemoryMutation)
def edit(entry_id: str, payload: EditEntry, db: Store = Depends(store)):
    return db.edit(entry_id, payload, payload.expected_revision)


@router.post("/entries/{entry_id}/confirm", response_model=MemoryMutation)
def confirm(entry_id: str, payload: Confirm, db: Store = Depends(store)):
    return db.confirm(
        entry_id, payload.replace_ids, payload.expected_revision, payload.replace_revisions
    )


@router.post("/entries/{entry_id}/delete")
def delete(entry_id: str, payload: DeleteMemory = DeleteMemory(), db: Store = Depends(store)):
    return db.delete(entry_id, payload.expected_revision)


@router.get("/history", response_model=list[StoredTurn])
def history(db: Store = Depends(store)):
    return db.history()


@router.post("/history/{turn_id}/capture", response_model=ChatCapture)
def capture_turn(turn_id: str, payload: TurnCapture, db: Store = Depends(store)):
    return db.capture_turn(turn_id, payload)


@router.post("/history/clear")
def clear_history(db: Store = Depends(store)):
    return db.clear_history()


@router.get("/export", response_model=MemoryExport)
def export(db: Store = Depends(store)):
    return db.export()


@router.post("/chat")
async def chat(
    payload: PersonalChat, config: Settings = Depends(authorize), db: Store = Depends(store)
):
    if len(payload.question) > config.max_question_chars:
        raise HTTPException(413, "Question exceeds configured limit")
    workspace_owner = await run_in_threadpool(lambda: db.owner_id)
    proposal = propose(
        payload.question, suggest=payload.suggest_memory, project_id=payload.project_id
    )
    if proposal.explicit:
        # Commands are local state proposals, not questions for a provider.
        answer, capture = await run_in_threadpool(
            db.save_chat,
            payload.question,
            "",
            expected_owner_id=workspace_owner,
            project_id=payload.project_id,
            allow_sensitive=payload.allow_sensitive,
            proposal=proposal,
        )
        return {"answer": answer, "mode": "memory-review", "sources": [], "capture": capture}

    if payload.history:
        options = payload.history.model_copy(
            update={"use_memory": payload.use_memory and payload.history.use_memory}
        )
        query = AskRequest(
            question=payload.question,
            history=options,
            entity_id=payload.project_id,
            allow_sensitive=payload.allow_sensitive,
            include_documents=False,
        )
        agent = PersonalAgent(personal_retriever(db, config, unbound_is_owner=True))
        result = await run_in_threadpool(agent.ask, bounded_request(query, config))
        answer, capture = await run_in_threadpool(
            db.save_chat,
            payload.question,
            result.answer,
            expected_owner_id=workspace_owner,
            project_id=payload.project_id,
            allow_sensitive=payload.allow_sensitive,
            proposal=proposal,
        )
        return {
            "answer": answer,
            "mode": "adaptive-local",
            "history_trace": result.history_trace,
            "sources": [
                {"path": e.path, "excerpt": e.value, "revision": e.revision}
                for e in result.evidence
            ],
            "capture": capture,
            "personal": {"intent": result.intent, "status": result.status},
        }

    if payload.use_memory:
        # Questions about the twin's own records, and questions about when something
        # happened, are answered locally from those records with their sources, history
        # and declared dates; they are never delegated to a provider.
        # A closed field such as "What is my name?" keeps its own exact lookup below.
        ask = AskRequest(question=payload.question, allow_sensitive=payload.allow_sensitive)
        intent = None if field_for_question(payload.question) else route_intent(ask)
        described = None
        relational = {"relationships", "projects", "recall"}
        if intent in relational and (
            # A chat scoped to one project keeps to that project's records.
            payload.project_id is not None or not await run_in_threadpool(_has_relationships, db)
        ):
            # Nothing reviewed could answer it, so chat does not pay for a second retrieval.
            intent = None
        if intent in ACCOUNTABILITY | {"profile", "timeline"} | relational:
            # Chat reads every record that names no subject as the owner's.
            retriever = personal_retriever(db, config, unbound_is_owner=True)
            if intent in relational:
                retriever = _RelationshipsOnly(retriever)
            described = await run_in_threadpool(
                PersonalAgent(retriever).ask, bounded_request(ask, config)
            )
        if (
            described is not None
            and intent == "timeline"
            and not any(item.purpose != "presentation" for item in described.evidence)
        ):
            # No record is about this time question; ordinary chat may still answer it.
            described = None
        if (
            described is not None
            and intent in relational
            and not any(claim.claim.kind == "relationship" for claim in described.claims)
        ):
            # No reviewed relationship answers this question; ordinary chat handles it.
            described = None
        if described is not None:
            _, capture = await run_in_threadpool(
                db.save_chat,
                payload.question,
                described.answer,
                expected_owner_id=workspace_owner,
                project_id=payload.project_id,
                allow_sensitive=payload.allow_sensitive,
                proposal=proposal,
            )
            response = {
                "answer": described.answer,
                "mode": "extractive",
                "sources": [
                    {"path": item.path, "excerpt": f"{item.field}: {item.value}"}
                    for item in described.evidence
                    if item.purpose != "presentation"
                ],
                "personal": {"intent": described.intent, "status": described.status},
            }
            if capture is not None:
                response["capture"] = capture
            return response

    recall = await run_in_threadpool(
        db.chat_recall,
        payload.question,
        project_id=payload.project_id,
        allow_sensitive=payload.allow_sensitive,
        use_memory=payload.use_memory,
    )
    private = list(recall.matches)
    doubted = []
    if payload.use_memory and not recall.conflict and not any(match.score > 0 for match in private):
        # Records chat does not use as fact can still explain why it has no answer.
        left_out = await run_in_threadpool(
            db.chat_recall,
            payload.question,
            project_id=payload.project_id,
            allow_sensitive=payload.allow_sensitive,
            uncertain=True,
        )
        doubted = [match for match in left_out.matches if match.score > 0]
    public, local = [], []
    if recall.field is None:
        # Exact personal fields are answered from the active memory store, never from
        # public sample profiles, stale prose, or an unscoped Markdown lookalike.
        options = dict(
            max_document_bytes=config.max_document_bytes,
            max_documents=config.max_knowledge_documents,
            max_corpus_bytes=config.max_knowledge_bytes,
        )
        public_knowledge = KnowledgeBase(config.knowledge_dir, **options)
        local_knowledge = KnowledgeBase(str(db.root / "knowledge"), **options)
        public = await run_in_threadpool(public_knowledge.search, payload.question)
        local = [
            Match(
                Document(m.document.title, "private/knowledge/" + m.document.path, m.document.text),
                m.excerpt,
                m.score,
            )
            for m in await run_in_threadpool(local_knowledge.search, payload.question)
        ]

    matches = sorted(private + local + public, key=lambda m: m.score, reverse=True)
    mode = "extractive"
    # A closed field with no authoritative match or a conflict cannot be delegated
    # to the model to guess, even if the owner requested provider delivery. Neither can a
    # question whose only matching records are disputed, inferred or outdated: a provider
    # is not handed them and must not guess what they leave open.
    if doubted:
        matches = [match for match in matches if match.score > 0]
        answer = _uncertain_answer(doubted, matches, payload.question)
    elif payload.allow_provider and (recall.field is None or private):
        provider_config = config.model_copy(deep=True)
        if provider_config.provider_state != "openai-compatible":
            from .memory import MemoryPermissionDenied

            raise MemoryPermissionDenied("A configured provider is required for disclosure")
        permitted = await run_in_threadpool(
            DisclosureManager(db).authorize,
            target_id(provider_config.llm_base_url, provider_config.llm_model),
            [("memory", m) for m in private]
            + [("private", m) for m in local]
            + [("public", m) for m in public],
            allow_sensitive=payload.allow_sensitive,
            chat_scope=True,
            project_id=payload.project_id,
            expected_owner_id=workspace_owner,
            recall_question=payload.question if recall.field is not None else None,
        )
        matches = context_matches(
            sorted(permitted, key=lambda m: m.score, reverse=True), config.max_context_chars
        )
        if matches or recall.field is None:
            # Stored transcripts are for display, not context for a model.
            answer, mode = await generate_answer(
                question=payload.question,
                history=[],
                matches=matches,
                settings=provider_config,
                private_memory=True,
            )
        else:
            answer = _local_answer([], use_memory=payload.use_memory)
    else:
        # A style default is useful to a generator, not a local factual answer.
        matches = [match for match in matches if match.score > 0]
        answer = (
            "Confirmed memories disagree about this field. Review them before using either value."
            if recall.conflict
            else _local_answer(matches, use_memory=payload.use_memory)
        )
    answer, capture = await run_in_threadpool(
        db.save_chat,
        payload.question,
        answer,
        expected_owner_id=workspace_owner,
        project_id=payload.project_id,
        allow_sensitive=payload.allow_sensitive,
        proposal=proposal,
    )
    response = {
        "answer": answer,
        "mode": mode,
        "sources": [
            {
                "path": match.document.path,
                "excerpt": match.excerpt,
                **(
                    {"reason": match.reason, "revision": match.revision}
                    if isinstance(match, ChatMemoryMatch)
                    else {}
                ),
            }
            for match in matches
        ],
    }
    if capture is not None:
        response["capture"] = capture
    if doubted:
        response["uncertain"] = [
            {
                "path": match.document.path,
                "excerpt": match.excerpt,
                "belief": match.belief,
                "revision": match.revision,
            }
            for match in doubted
        ]
    if recall.field is not None:
        response["recall"] = {
            "field": recall.field,
            "status": (
                "disputed"
                if recall.conflict
                else "available"
                if matches
                else "unavailable"
                if payload.use_memory
                else "disabled"
            ),
        }
    return response

from functools import lru_cache

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from . import __version__
from .audit import AuditLog
from .collaboration import CollaborationOrchestrator
from .config import Settings, get_settings
from .followup_retrieval import retrieve_chat_context
from .intelligence import router as intelligence_router
from .knowledge import KnowledgeBase, KnowledgeLoadError
from .memory import (
    MemoryConflict,
    MemoryError,
    MemoryInputError,
    MemoryNotFound,
    MemoryPermissionDenied,
)
from .memory_time import TimeRangeError
from .personal import authorize
from .personal import router as personal_router
from .provider import ProviderError, context_matches, generate_answer
from .request_id import RequestIDMiddleware
from .request_limits import RequestBodyLimitMiddleware
from .schemas import (
    ChatRequest,
    ChatResponse,
    CollaborationRequest,
    CollaborationResponse,
    CollaborationStage,
    ProfileResponse,
    Source,
)

app = FastAPI(
    title="Agent-Me API",
    description=(
        "Agent-Me — an open-source, auditable AI Twin built with personal knowledge, "
        "retrieval, multi-agent reasoning, verification, and inspectable execution traces."
    ),
    version=__version__,
)


app.include_router(personal_router)
app.include_router(intelligence_router)
settings = get_settings()
app.add_middleware(RequestBodyLimitMiddleware, settings=settings)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
    expose_headers=["X-Request-ID"],
)
app.add_middleware(RequestIDMiddleware)


@app.middleware("http")
async def private_no_cache(request: Request, call_next):
    """Prevent storage of responses that can contain personal knowledge."""
    response = await call_next(request)
    db = getattr(request.state, "personal_store", None)
    if db is not None:
        route = request.scope.get("route")
        operation = "api." + route.endpoint.__name__
        outcome = (
            "succeeded"
            if response.status_code < 400
            else "denied"
            if response.status_code < 500
            else "failed"
        )
        await run_in_threadpool(AuditLog(db).record, operation, outcome, actor="api")
    is_qa_response = request.method == "POST" and request.url.path in {
        "/api/v1/chat",
        "/api/v1/collaborate",
    }
    if is_qa_response or request.url.path.startswith("/api/v1/personal"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(MemoryError)
async def memory_error_handler(_request: Request, error: MemoryError):
    detail: str | dict = str(error)
    if isinstance(error, MemoryConflict) and error.conflicts is not None:
        detail = {
            "message": str(error),
            "conflict_ids": list(error.conflicts),
            "conflict_revisions": error.conflicts,
        }
    status = 409
    if isinstance(error, MemoryNotFound):
        status = 404
    elif isinstance(error, MemoryPermissionDenied):
        status = 403
    elif isinstance(error, MemoryInputError):
        status = 422
    return JSONResponse(status_code=status, content={"detail": detail})


@app.exception_handler(TimeRangeError)
async def time_range_handler(_request: Request, error: TimeRangeError):
    return JSONResponse(status_code=422, content={"detail": str(error)})


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, error: RequestValidationError):
    if request.url.path.startswith("/api/v1/personal"):
        # The body is parsed before the route's own token check runs, so a malformed body
        # must not answer before "disabled" (404) or "token required" (401).
        config = request.app.dependency_overrides.get(get_settings, get_settings)()
        try:
            authorize(config, request.headers.get("authorization", ""))
        except HTTPException as refused:
            return JSONResponse(status_code=refused.status_code, content={"detail": refused.detail})

    # Validation must not echo submitted values, and must stay valid UTF-8 and JSON when the
    # body holds an unpaired Unicode surrogate or NaN.
    # A field name the caller chose is shown shortened; the one message that quotes a
    # submitted value is replaced.
    def safe(value):
        if not isinstance(value, str):
            return value
        text = value.encode("utf-8", "backslashreplace").decode()
        return text if len(text) <= 100 else text[:100] + "…"

    def message(item):
        if item["type"] == "union_tag_invalid":
            return "Input tag does not match any of the expected tags"
        return safe(item["msg"])

    errors = error.errors()
    return JSONResponse(
        status_code=422,
        content={
            "detail": [
                {
                    "loc": [safe(part) for part in item["loc"]],
                    "msg": message(item),
                    "type": item["type"],
                }
                for item in errors[:20]
            ],
            "errors_truncated": len(errors) > 20,
        },
    )


_PROVIDER_ERROR_MESSAGES = {
    "provider_configuration_incomplete": "Provider configuration is incomplete.",
    "provider_response_invalid": "Answer provider returned an invalid response.",
    "provider_response_too_large": "Answer provider response exceeds the configured limit.",
    "provider_timeout": "Answer provider timed out.",
    "provider_rate_limited": "Answer provider is rate-limiting requests.",
    "provider_request_failed": "Answer provider rejected the request.",
    "provider_unavailable": "Answer provider is temporarily unavailable.",
}


class SemanticLimitError(Exception):
    """A route-level size limit with a stable client-facing code."""

    def __init__(self, *, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


@lru_cache(maxsize=16)
def _knowledge_base(
    directory: str,
    max_document_bytes: int,
    max_knowledge_documents: int,
    max_knowledge_bytes: int,
) -> KnowledgeBase:
    return KnowledgeBase(
        directory,
        max_document_bytes=max_document_bytes,
        max_documents=max_knowledge_documents,
        max_corpus_bytes=max_knowledge_bytes,
    )


def _configured_knowledge_base(config: Settings) -> KnowledgeBase:
    return _knowledge_base(
        config.knowledge_dir,
        config.max_document_bytes,
        config.max_knowledge_documents,
        config.max_knowledge_bytes,
    )


@app.exception_handler(SemanticLimitError)
async def semantic_limit_error(_: Request, error: SemanticLimitError) -> JSONResponse:
    return JSONResponse(
        status_code=413,
        content={"detail": error.detail, "code": error.code},
    )


@app.exception_handler(ProviderError)
async def provider_error(_: Request, error: ProviderError) -> JSONResponse:
    return JSONResponse(
        status_code=error.status_code,
        content={
            "detail": _PROVIDER_ERROR_MESSAGES.get(
                error.code, "Answer provider is temporarily unavailable."
            ),
            "code": error.code,
        },
    )


@app.exception_handler(KnowledgeLoadError)
async def knowledge_load_error(_: Request, error: KnowledgeLoadError) -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={
            "detail": "Knowledge base is temporarily unavailable.",
            "code": error.code,
        },
    )


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "healthy"}


@app.get("/ready", responses={503: {"description": "No knowledge documents are loaded"}})
async def ready(
    config: Settings = Depends(get_settings),
) -> JSONResponse:
    knowledge = _configured_knowledge_base(config)
    documents = await run_in_threadpool(knowledge.documents)
    is_ready = bool(documents) and config.provider_state != "misconfigured"
    content: dict[str, object] = {
        "status": "ready" if is_ready else "not_ready",
        "knowledge_documents": len(documents),
        "answer_mode": config.provider_state,
    }
    return JSONResponse(status_code=200 if is_ready else 503, content=content)


@app.get("/api/v1/profile", response_model=ProfileResponse)
async def profile(config: Settings = Depends(get_settings)) -> ProfileResponse:
    return ProfileResponse(
        personal_enabled=config.personal_enabled,
        name=config.app_name,
        description=config.app_description,
        max_question_chars=config.max_question_chars,
        max_history_chars=config.max_history_chars,
        external_provider_enabled=config.provider_state == "openai-compatible",
    )


@app.post("/api/v1/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest, config: Settings = Depends(get_settings)) -> ChatResponse:
    if len(payload.question) > config.max_question_chars:
        raise SemanticLimitError(
            code="question_too_large",
            detail="question exceeds configured limit",
        )
    if sum(len(turn.content) for turn in payload.history) > config.max_history_chars:
        raise SemanticLimitError(
            code="history_too_large",
            detail="history exceeds configured limit",
        )
    knowledge = _configured_knowledge_base(config)
    matches = await run_in_threadpool(retrieve_chat_context, knowledge, payload, config)
    answer, mode = await generate_answer(
        question=payload.question,
        history=payload.history,
        matches=matches,
        settings=config,
    )
    response_matches = (
        context_matches(matches, config.max_context_chars)
        if mode == "openai-compatible"
        else matches
    )
    return ChatResponse(
        answer=answer,
        mode=mode,
        sources=[
            Source(
                title=match.document.title,
                path=match.document.path,
                excerpt=match.excerpt,
                score=match.score,
            )
            for match in response_matches
        ],
    )


@app.post("/api/v1/collaborate", response_model=CollaborationResponse)
async def collaborate(
    payload: CollaborationRequest,
    config: Settings = Depends(get_settings),
) -> CollaborationResponse:
    if len(payload.question) > config.max_question_chars:
        raise SemanticLimitError(
            code="question_too_large",
            detail="question exceeds configured limit",
        )
    knowledge = _configured_knowledge_base(config)
    result = await run_in_threadpool(
        CollaborationOrchestrator(retriever=knowledge).run,
        question=payload.question,
        verify=payload.workflow == "verified",
    )
    return CollaborationResponse(
        run_id=result.run_id,
        workflow=result.workflow,
        answer=result.answer,
        grounded=result.grounded,
        sources=[
            Source(
                title=match.document.title,
                path=match.document.path,
                excerpt=match.excerpt,
                score=match.score,
            )
            for match in result.matches
        ],
        trace=[
            CollaborationStage(
                sequence=stage.sequence,
                agent=stage.agent,
                outcome=stage.outcome,
                summary=stage.summary,
                metrics=stage.metrics,
            )
            for stage in result.trace
        ],
    )

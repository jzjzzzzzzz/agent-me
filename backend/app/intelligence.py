"""Additional private owner routes; public deployment has no access."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, field_validator

from . import decisions, planning, proactive, reflection, twin_atlas
from .config import Settings
from .history import Contract
from .memory import Store
from .memory_models import MemoryMutation, MemoryRecord, valid_unicode
from .personal import authorize, store
from .registry import REGISTRY
from .temporal_metric import Calculation, calculate

router = APIRouter(prefix="/api/v1/personal", tags=["adaptive workspace"])


@router.post("/twin", response_model=twin_atlas.Atlas)
def read_twin(
    payload: twin_atlas.AtlasRequest,
    db: Store = Depends(store),
    config: Settings = Depends(authorize),
):
    """Preview the twin locally without saving a prompt or asking a remote model."""
    if len(payload.question) > config.max_question_chars:
        raise HTTPException(413, "Question exceeds configured limit")
    return twin_atlas.build(db, payload)


class CalendarQuestion(Contract):
    question: str = Field(min_length=1, max_length=500)
    _unicode = field_validator("question")(valid_unicode)


class CalendarAnswer(Contract):
    result: Calculation | None


@router.post("/twin/calendar", response_model=CalendarAnswer)
def date_shift(payload: CalendarQuestion, config: Settings = Depends(authorize)):
    """Standalone civil arithmetic. No review-store access, lookups or writes."""
    if len(payload.question) > config.max_question_chars:
        raise HTTPException(413, "Question exceeds configured limit")
    return CalendarAnswer(result=calculate(payload.question))


@router.post("/decisions", response_model=MemoryRecord)
def create_choice(payload: decisions.Observation, db: Store = Depends(store)):
    return decisions.propose(db, payload)


@router.get("/decisions", response_model=list[decisions.Historical])
def choices(project_id: str | None = None, db: Store = Depends(store)):
    return decisions.history(db, project_id)


@router.post("/decisions/compare", response_model=decisions.Estimate)
def compare(payload: decisions.Compare, db: Store = Depends(store)):
    return decisions.compare(db, payload)


@router.post("/decisions/{item_id}/feedback", response_model=MemoryMutation)
def feedback(item_id: str, payload: decisions.Feedback, db: Store = Depends(store)):
    return decisions.feedback(db, item_id, payload)


@router.post("/learning/signals", response_model=reflection.ProposalReceipt)
def signal(payload: reflection.Signal, db: Store = Depends(store)):
    return reflection.propose_signal(db, payload)


@router.get("/timeline", response_model=list[reflection.Moment])
def timeline(project_id: str | None = None, db: Store = Depends(store)):
    return reflection.timeline(db, project_id)


@router.get("/inbox", response_model=proactive.Delivery)
def inbox(db: Store = Depends(store)):
    return proactive.process(db)


@router.post("/inbox/policy", response_model=proactive.Delivery)
def configure_inbox(payload: proactive.Configure, db: Store = Depends(store)):
    return proactive.process(db, payload)


@router.post("/inbox/check", response_model=proactive.Delivery)
def check_inbox(payload: proactive.Review, db: Store = Depends(store)):
    return proactive.process(db, payload)


@router.post("/inbox/feedback", response_model=proactive.Delivery)
def respond(payload: proactive.Respond, db: Store = Depends(store)):
    return proactive.process(db, payload)


@router.get("/agenda", response_model=list[planning.AgendaItem])
def read_agenda(db: Store = Depends(store)):
    return planning.agenda(db)


@router.get("/tools/registry")
def registry(db: Store = Depends(store)):
    return [tool.describe() for tool in REGISTRY.values()]

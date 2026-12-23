"""Additional private owner routes; public deployment has no access."""

from fastapi import APIRouter, Depends

from . import decisions, reflection
from .memory import Store
from .memory_models import MemoryMutation, MemoryRecord
from .personal import store

router = APIRouter(prefix="/api/v1/personal", tags=["adaptive workspace"])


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

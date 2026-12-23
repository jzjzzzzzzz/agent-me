"""Static in-process registry. Only typed, transactional implementations are discoverable."""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from .agency_models import NoteCreateArgs, TaskCompleteArgs, TaskCreateArgs, ToolName
from .history import Contract


class Effect(Contract):
    table: Literal["tasks", "notes"]
    id: str
    revision: int = Field(ge=1)
    changed: bool


@dataclass(frozen=True)
class Tool:
    name: ToolName
    description: str
    input_model: type[BaseModel]
    capability: Literal["workspace_tasks", "workspace_notes"]
    timeout_seconds: float = 2.0
    output_model: type[BaseModel] = Effect

    def describe(self):
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_model.model_json_schema(),
            "output_schema": self.output_model.model_json_schema(),
            "capability": self.capability,
            "risk": "local_write",
            "approval": "exact_digest",
            "timeout_seconds": self.timeout_seconds,
            "reversible": "unchanged_effect",
            "idempotency": "operation_key",
            "failure": "atomic_rollback",
            "attempts": 3,
            "audit": ["stage", "outcome", "timestamp", "plan_id"],
        }


REGISTRY = {
    spec.name: spec
    for spec in (
        Tool(
            "tasks.create",
            "Create a scoped task with optional priority and prerequisite tasks.",
            TaskCreateArgs,
            "workspace_tasks",
        ),
        Tool(
            "tasks.complete",
            "Complete one ready task at its reviewed revision.",
            TaskCompleteArgs,
            "workspace_tasks",
        ),
        Tool(
            "notes.create",
            "Save a project note or a reviewed local report.",
            NoteCreateArgs,
            "workspace_notes",
        ),
    )
}

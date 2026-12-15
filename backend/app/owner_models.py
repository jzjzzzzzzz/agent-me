"""Content-free audit and portable owner-control contracts."""

from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


class AuditEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    owner_id: str
    actor: Literal["core", "api", "cli"]
    operation: str = Field(pattern=r"^[a-z][a-z0-9_.]{0,79}$")
    outcome: Literal["succeeded", "denied", "failed"]
    counts: dict[
        Annotated[str, Field(pattern=r"^[a-z_]{1,40}$")], Annotated[int, Field(ge=0, strict=True)]
    ] = Field(default_factory=dict, max_length=10)
    created_at: AwareDatetime


class ReplayKey(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: str
    key: str = Field(pattern=r"^[0-9a-f]{64}$")


ARCHIVE_KEYS = {
    "tool_permissions",
    "action_plans",
    "action_events",
    "retention_plans",
    "consolidation_plans",
    "source_approvals",
    "disclosure_permissions",
}


class ImportArchive(BaseModel):
    """Historical authority is inspectable data, never a runnable grant or plan."""

    model_config = ConfigDict(extra="forbid")
    id: str
    owner_id: str
    source_version: Literal[6, 7, 8, 9, 10]
    snapshot_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    authority: dict[str, list[dict]] = Field(max_length=7)
    created_at: AwareDatetime

    @field_validator("authority")
    @classmethod
    def registered_keys(cls, value):
        if not set(value) <= ARCHIVE_KEYS:
            raise ValueError("Archive has unregistered authority categories")
        return value


class ImportPreview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_version: Literal[6, 7, 8, 9, 10]
    owner_id: str
    destination_owner_id: str | None = None
    counts: dict[str, int]
    tool_permissions_restored: Literal[False] = False
    executable_plans_restored: Literal[False] = False
    learning_sources_require_review: Literal[True] = True
    provider_permissions_restored: Literal[False] = False


class ImportResult(ImportPreview):
    imported: Literal[True] = True
    archive_id: str


class ImportDestination(BaseModel):
    model_config = ConfigDict(extra="forbid")
    owner_id: str
    empty: bool = Field(strict=True)
    max_snapshot_bytes: int = Field(ge=1, le=16 * 1024 * 1024)
    max_request_body_bytes: int = Field(ge=1024, le=10_000_000)


class RevisionDelete(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=1, strict=True)


class WorkspacePurge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_owner_id: str = Field(min_length=1, max_length=100)
    confirmation: Literal["erase-personal-workspace"]


class ActionDelete(RevisionDelete):
    purge_output: bool = Field(default=False, strict=True)
    expected_output_revision: int | None = Field(default=None, ge=1, strict=True)


class SourceDelete(RevisionDelete):
    forget_memories: bool = Field(default=False, strict=True)


class DisclosurePolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    enabled: bool = Field(default=False, strict=True)
    target_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    labels: list[Literal["public", "private", "sensitive"]] = Field(
        default_factory=lambda: ["public", "private"], max_length=3
    )
    # "question" lets reviewed words of a question go to the provider for word-pair
    # suggestions (see suggestion.py). It is off unless the owner lists it.
    namespaces: list[Literal["public", "private", "memory", "question"]] = Field(
        default_factory=lambda: ["public", "memory"], max_length=4
    )
    entity_ids: list[str] | None = Field(default=None, max_length=100)
    memory_ids: list[str] | None = Field(default=None, max_length=100)
    document_paths: list[str] | None = Field(default=None, max_length=100)

    @field_validator("entity_ids", "memory_ids", "document_paths")
    @classmethod
    def bounded_names(cls, values):
        if values is not None:
            if len(values) != len(set(values)):
                raise ValueError("Disclosure scope names must be unique")
            for value in values:
                if not value.strip() or len(value) > 300:
                    raise ValueError("Disclosure scope names must be bounded and nonblank")
                try:
                    value.encode("utf-8")
                except UnicodeError:
                    raise ValueError("Disclosure scope names must be valid Unicode") from None
        return values


def _equivalent_term(value: str) -> str:
    import unicodedata

    value = unicodedata.normalize("NFKC", value).strip()
    if not value or len(value) > 60:
        raise ValueError("A term must have 1 to 60 characters")
    if any(unicodedata.category(char)[0] == "C" for char in value):
        raise ValueError("A term cannot contain control characters")
    # A term is matched as whole words, so "C++" would be matched as "C" and "I/O" as "I" and
    # "O". Only letters, numbers, combining marks, spaces, hyphens and apostrophes are kept.
    if any(unicodedata.category(char)[0] not in "LMN" and char not in " -'’" for char in value):
        raise ValueError("A term can contain only letters, numbers, spaces, - and '")
    return value


class TermEquivalence(BaseModel):
    """Words the owner says mean the same, such as "move" and 搬."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    terms: list[str] = Field(min_length=2, max_length=8)

    @field_validator("terms")
    @classmethod
    def distinct_terms(cls, value):
        terms = [_equivalent_term(item) for item in value]
        if len({item.casefold() for item in terms}) != len(terms):
            raise ValueError("Equivalent terms must differ")
        return terms


class EquivalencePolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    groups: list[TermEquivalence] = Field(default_factory=list, max_length=200)


class EquivalenceSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    policy: EquivalencePolicy


class PendingEquivalence(TermEquivalence):
    """A group a model suggested and the owner has not reviewed. Retrieval never reads it."""

    id: str = Field(pattern=r"^[0-9a-f]{32}$")


class SuggestionState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    pending: list[PendingEquivalence] = Field(default_factory=list, max_length=50)


class SuggestionRequest(BaseModel):
    """The exact words the owner agreed to send, and the reviews that consent rests on."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    terms: list[str] = Field(min_length=1, max_length=12)
    language: str = Field(pattern=r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8}){0,3}$")
    expected_revision: int = Field(ge=1, strict=True)
    expected_disclosure_revision: int = Field(ge=1, strict=True)
    reviewed_target_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    allow_provider: bool = Field(default=False, strict=True)

    @field_validator("terms")
    @classmethod
    def distinct_terms(cls, value):
        terms = [_equivalent_term(item) for item in value]
        if len({item.casefold() for item in terms}) != len(terms):
            raise ValueError("Terms must differ")
        return terms


class QuestionTerms(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    question: str = Field(min_length=1, max_length=500)

    @field_validator("question")
    @classmethod
    def valid_text(cls, value):
        try:
            value.encode("utf-8")
        except UnicodeError:
            raise ValueError("A question must be valid Unicode") from None
        return value


class AcceptedSuggestion(BaseModel):
    """Accept a pending group as suggested, or with the terms the owner corrected."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    id: str = Field(pattern=r"^[0-9a-f]{32}$")
    terms: list[str] | None = Field(default=None, min_length=2, max_length=8)

    @field_validator("terms")
    @classmethod
    def distinct_terms(cls, value):
        return None if value is None else TermEquivalence(terms=value).terms


class SuggestionReview(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    expected_revision: int = Field(ge=1, strict=True)
    expected_equivalents_revision: int = Field(ge=1, strict=True)
    accept: list[AcceptedSuggestion] = Field(default_factory=list, max_length=50)
    discard: list[Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]] = Field(
        default_factory=list, max_length=50
    )

    @model_validator(mode="after")
    def decided_once(self):
        ids = [item.id for item in self.accept] + self.discard
        if not ids or len(set(ids)) != len(ids):
            raise ValueError("Decide each suggestion once, and at least one")
        return self


class DisclosureSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)
    policy: DisclosurePolicy

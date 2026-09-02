"""Person wire schemas.

Note what is absent. There is no name field, no email, no date of birth and no
free-text field the UI presents as an identity — ADR-008 makes subjects
pseudonymous by schema, and a schema that accepted a name would make the
database able to hold one regardless of what the interface offers.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.enums import AgeBand

#: Trimmed on the way in and required to be non-empty afterwards, so " " is
#: rejected rather than stored as a code nobody can search for.
PersonCode = Annotated[str, Field(min_length=1, max_length=64)]


class PersonBase(BaseModel):
    code: PersonCode = Field(
        description="Pseudonym for the subject, unique within your own work — e.g. 'Person A'",
        examples=["Person A"],
    )
    description: str | None = Field(
        default=None,
        max_length=2000,
        description="Cohort, study arm, or context. Never identifying information.",
    )
    age_band: AgeBand | None = Field(
        default=None, description="Coarse age grouping; omit when not recorded"
    )
    attributes: dict[str, Any] = Field(
        default_factory=dict,
        description="Open-ended research context, stored as JSON",
    )

    @field_validator("code", "description", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("description", mode="after")
    @classmethod
    def _empty_description_is_absent(cls, value: str | None) -> str | None:
        return value or None


class PersonCreate(PersonBase):
    """Everything needed to create a subject. The owner is the caller."""


class PersonUpdate(BaseModel):
    """A partial update. Every field is optional; omitted fields are untouched.

    ``code`` is deliberately narrowed to a non-optional string when present:
    ``None`` would mean "clear the pseudonym", and a subject with no code cannot
    be found again.
    """

    model_config = ConfigDict(extra="forbid")

    code: PersonCode | None = None
    description: str | None = Field(default=None, max_length=2000)
    age_band: AgeBand | None = None
    attributes: dict[str, Any] | None = None

    @field_validator("code", "description", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class PersonRead(BaseModel):
    """A subject as returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    owner_id: uuid.UUID
    code: str
    description: str | None
    age_band: AgeBand | None
    attributes: dict[str, Any]
    created_at: datetime
    updated_at: datetime

    #: How much conversation data hangs off this subject. Computed in the same
    #: query as the row, so a list of twenty-five persons is one round trip
    #: rather than fifty-one.
    session_count: int = Field(default=0, ge=0)
    message_count: int = Field(default=0, ge=0)

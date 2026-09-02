"""ConversationSession wire schemas.

Every name here carries the ``Conversation`` prefix. ``SessionSummary`` already
exists in ``schemas/auth.py`` and means an authentication session, and OpenAPI
component names are global — two schemas called ``SessionRead`` would collide in
the generated TypeScript and one of them would silently win.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.enums import SessionChannel, SessionStatus

SessionTitle = Annotated[str, Field(min_length=1, max_length=200)]


class ConversationSessionCreate(BaseModel):
    person_id: uuid.UUID = Field(description="The subject this conversation belongs to")
    title: SessionTitle = Field(examples=["Intake call, 12 March"])
    notes: str | None = Field(
        default=None, max_length=4000, description="Researcher's own notes on the session"
    )
    channel: SessionChannel = Field(
        default=SessionChannel.CHAT, description="How the conversation reached the platform"
    )
    status: SessionStatus = Field(default=SessionStatus.DRAFT)
    started_at: datetime | None = Field(
        default=None,
        description="When the conversation took place. Defaults to now. "
        "An imported conversation from March carries March's timestamp, "
        "not today's.",
    )
    ended_at: datetime | None = None

    @model_validator(mode="after")
    def _end_after_start(self) -> Self:
        if (
            self.ended_at is not None
            and self.started_at is not None
            and self.ended_at < self.started_at
        ):
            raise ValueError("ended_at cannot precede started_at")
        return self


class ConversationSessionUpdate(BaseModel):
    """A partial update; omitted fields are untouched.

    Closing a session (``status: CLOSED``) stamps ``ended_at`` if it is still
    open, so a closed session always has an end. See ``SessionService.update``.
    """

    model_config = ConfigDict(extra="forbid")

    title: SessionTitle | None = None
    notes: str | None = Field(default=None, max_length=4000)
    channel: SessionChannel | None = None
    status: SessionStatus | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None


class ConversationSessionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    person_id: uuid.UUID
    created_by: uuid.UUID
    title: str
    notes: str | None
    channel: SessionChannel
    status: SessionStatus
    started_at: datetime
    ended_at: datetime | None
    message_count: int = Field(ge=0)
    created_at: datetime
    updated_at: datetime

    #: Denormalised from the parent so a session list does not need a second
    #: request to render "Person A — Intake call". Read-only; the person is
    #: changed through the person endpoints.
    person_code: str | None = Field(
        default=None, description="The owning subject's pseudonym, for display"
    )

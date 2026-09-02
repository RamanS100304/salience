"""Message wire schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.enums import Speaker
from app.models.message import MAX_MESSAGE_LENGTH

#: The same bound the database check constraint enforces. Declared in one place
#: (``models/message.py``) and imported here, so the two can never disagree.
MessageContent = Annotated[str, Field(min_length=1, max_length=MAX_MESSAGE_LENGTH)]

#: A single import is capped rather than unbounded. The cap is what stops one
#: request from holding a session's row lock — and therefore blocking every
#: other append to that conversation — for an unbounded length of time.
MAX_BULK_MESSAGES = 500


class MessageCreate(BaseModel):
    content: MessageContent = Field(examples=["I have not slept properly in three weeks."])
    speaker: Speaker = Field(default=Speaker.SUBJECT)
    sent_at: datetime | None = Field(
        default=None,
        description="When the turn was spoken. Defaults to now. Analytics buckets "
        "on this, never on the row's creation time.",
    )

    @field_validator("content", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class MessageBulkCreate(BaseModel):
    """A whole transcript, imported in one transaction.

    Order matters: ``sequence_no`` is allocated in the order given, so the list
    is the conversation as it happened. The client is responsible for parsing
    CSV, JSON or pasted text into this shape — parsing belongs next to the file
    picker, and the API takes one well-defined structure rather than three.
    """

    messages: list[MessageCreate] = Field(min_length=1, max_length=MAX_BULK_MESSAGES)


class MessageUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: MessageContent | None = None
    speaker: Speaker | None = None
    sent_at: datetime | None = None

    @field_validator("content", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class MessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    session_id: uuid.UUID
    sequence_no: int = Field(ge=1, description="1-based position in the transcript")
    speaker: Speaker
    content: str
    sent_at: datetime
    created_at: datetime
    updated_at: datetime

    # ``idempotency_key`` is deliberately not exposed. It is a client's retry
    # token, it identifies nothing the client does not already know, and
    # returning it would invite treating it as a second identifier for the row.


class MessageBulkResult(BaseModel):
    """What an import produced."""

    created: int = Field(ge=0, description="Messages written")
    first_sequence_no: int = Field(ge=1)
    last_sequence_no: int = Field(ge=1)
    message_count: int = Field(ge=0, description="The session's total after the import")

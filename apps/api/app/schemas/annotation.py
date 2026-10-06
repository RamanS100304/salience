"""Wire schemas for annotation: reviewer notes and tags (M5a).

One module for both, because they answer the same question — what a person
thought about a turn — and share the one shape that names that person,
``Annotator``.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.enums import TagColor
from app.core.permissions import Role
from app.models.reviewer_note import MAX_NOTE_LENGTH
from app.models.tag import MAX_TAG_NAME_LENGTH

#: Most tags one user may have on one turn. A tag is a label; a turn wearing
#: twenty of one person's labels is a client bug, not an annotation.
MAX_TAGS_PER_MESSAGE = 20

NoteBody = Annotated[str, Field(min_length=1, max_length=MAX_NOTE_LENGTH)]
TagName = Annotated[str, Field(min_length=1, max_length=MAX_TAG_NAME_LENGTH)]


def _strip(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


class Annotator(BaseModel):
    """Who wrote a note or applied a tag.

    A name and a role, never an email address: every role can read every
    annotation on a turn it can read, and an address is not needed to know
    whose judgement a note records.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    full_name: str
    role: Role


# --------------------------------------------------------------------- notes --
class ReviewerNoteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: NoteBody = Field(examples=["Language escalates from turn 3; worth a second reviewer."])

    _strip_body = field_validator("body", mode="before")(_strip)


class ReviewerNoteUpdate(BaseModel):
    """An edit, and the revision it was made against.

    ``revision`` is required. It is what turns two people editing one note at
    once into a 409 for the second, instead of a silent overwrite of the first.
    """

    model_config = ConfigDict(extra="forbid")

    body: NoteBody
    revision: int = Field(ge=1, description="The note's `revision` as the editor last read it")

    _strip_body = field_validator("body", mode="before")(_strip)


class ReviewerNoteRead(BaseModel):
    """One note in a turn's thread."""

    id: uuid.UUID
    message_id: uuid.UUID
    body: str
    author: Annotator
    revision: int = Field(ge=1, description="1 as written; one more for every edit")
    edited_by: Annotator | None = Field(
        description="Who wrote the current body, when it is not the original"
    )
    edited_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ReviewerNoteRevisionRead(BaseModel):
    """A body a note used to have, kept when an edit replaced it."""

    revision: int = Field(ge=1)
    body: str
    written_by: Annotator
    written_at: datetime = Field(description="When this body was written")
    superseded_at: datetime = Field(description="When an edit replaced it")


# ---------------------------------------------------------------------- tags --
class TagCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: TagName = Field(examples=["Escalation"])
    color: TagColor = TagColor.SLATE

    _strip_name = field_validator("name", mode="before")(_strip)


class TagRead(BaseModel):
    """A tag in the caller's own vocabulary."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    color: TagColor
    created_at: datetime


class AppliedTag(BaseModel):
    """A tag as it sits on a turn: the tag, and who applied it when.

    ``tagged_by`` is always the tag's owner (ADR-045), so it is also whose
    vocabulary the tag comes from.
    """

    id: uuid.UUID = Field(description="The tag's id")
    name: str
    color: TagColor
    tagged_by: Annotator
    tagged_at: datetime


class MessageTagsUpdate(BaseModel):
    """The complete set of the caller's own tags this turn should carry.

    Replaces the caller's tags only. Tags other people applied are theirs, and
    are left exactly as they were.
    """

    model_config = ConfigDict(extra="forbid")

    tag_ids: list[uuid.UUID] = Field(max_length=MAX_TAGS_PER_MESSAGE)

    @field_validator("tag_ids")
    @classmethod
    def _distinct(cls, value: list[uuid.UUID]) -> list[uuid.UUID]:
        if len(set(value)) != len(value):
            raise ValueError("tag_ids must not repeat a tag")
        return value


class MessageTags(BaseModel):
    """Every tag on one turn, by everyone, after a change."""

    message_id: uuid.UUID
    tags: list[AppliedTag]

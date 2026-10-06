"""The annotation read the transcript and the tag endpoint share (M5a)."""

from __future__ import annotations

import uuid
from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.message import Message
from app.models.reviewer_note import ReviewerNote
from app.models.tag import MessageTag, Tag
from app.models.user import User
from app.repositories.protocols import AnnotationSummary, AppliedTagRow


class AnnotationRepository:
    """Read-only: each turn's live note count and applied tags, for a slice at once."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def summaries(
        self, message_ids: Sequence[uuid.UUID]
    ) -> dict[uuid.UUID, AnnotationSummary]:
        """Note counts and tags for every requested turn, in one statement.

        The turns themselves are the driving rows, so a turn with no notes and
        no tags still comes back — as zero and empty — and every requested id
        has an entry. Notes are counted in a grouped sub-select joined once per
        turn; tags arrive one row each, with the tag's owner, oldest first.
        Folding both into one statement is one round trip where two would be
        two; on Neon that is 0.4 s off every transcript slice.
        """
        if not message_ids:
            return {}
        note_counts = (
            select(ReviewerNote.message_id, func.count().label("notes"))
            .where(ReviewerNote.message_id.in_(message_ids), ReviewerNote.deleted_at.is_(None))
            .group_by(ReviewerNote.message_id)
            .subquery("note_counts")
        )
        query = (
            select(
                Message.id,
                func.coalesce(note_counts.c.notes, 0),
                Tag.id,
                Tag.name,
                Tag.color,
                MessageTag.created_at,
                User.id,
                User.full_name,
                User.role,
            )
            .select_from(Message)
            .outerjoin(note_counts, note_counts.c.message_id == Message.id)
            .outerjoin(MessageTag, MessageTag.message_id == Message.id)
            .outerjoin(Tag, Tag.id == MessageTag.tag_id)
            .outerjoin(User, User.id == MessageTag.tagged_by)
            .where(Message.id.in_(message_ids))
            .order_by(Message.id, MessageTag.created_at, Tag.name)
        )
        counts: dict[uuid.UUID, int] = {}
        tags: dict[uuid.UUID, list[AppliedTagRow]] = {}
        for row in (await self.session.execute(query)).all():
            message_id, notes, tag_id, name, color, tagged_at, user_id, full_name, role = row
            counts[message_id] = int(notes)
            applied = tags.setdefault(message_id, [])
            if tag_id is not None:
                applied.append(
                    AppliedTagRow(
                        tag_id=tag_id,
                        name=name,
                        color=color,
                        tagged_at=tagged_at,
                        tagger_id=user_id,
                        tagger_name=full_name,
                        tagger_role=role,
                    )
                )
        return {
            message_id: AnnotationSummary(note_count=counts[message_id], tags=tuple(applied))
            for message_id, applied in tags.items()
        }

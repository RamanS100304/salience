"""Tag use cases (M5a).

**Whose vocabulary (ADR-045).** Every user owns one and tags only with it — a
Reviewer included, since a vocabulary is not subject data and owning one needs
no subject. ``ConversationAccessPolicy.vocabulary_owner`` is where that is
decided, so a shared vocabulary later would change one method.

**Replacing a turn's tags replaces only the caller's.** Several people may tag
one turn; ``PUT /messages/{id}/tags`` sets the caller's set and leaves everyone
else's exactly as it was. That is what makes "replace" safe with more than one
annotator: one person's PUT can never delete another's judgement. Replacements
on one turn are serialised by a row lock on the turn, so two concurrent PUTs by
one person end with one of the two requested sets — never a mixture.

**Tagging needs read reach only**, as a note does (ADR-044), and like a note it
is allowed on a CLOSED conversation: it changes nothing in the transcript.

**The audit trail records tag ids, never tag names.** A name on a turn is a
judgement about the person who said it.
"""

from __future__ import annotations

import uuid

from app.core.context import RequestContext
from app.core.exceptions import ConflictError, ValidationFailedError
from app.core.pagination import Page, PageParams
from app.models.audit_log import AuditAction
from app.models.user import User
from app.repositories.protocols import (
    AnnotationReaderProtocol,
    AnnotationSummary,
    MessageRepositoryProtocol,
    TagRepositoryProtocol,
)
from app.repositories.unit_of_work import UnitOfWork
from app.schemas.annotation import (
    Annotator,
    AppliedTag,
    MessageTags,
    MessageTagsUpdate,
    TagCreate,
    TagRead,
)
from app.services.access_policy import ConversationAccessPolicy
from app.services.audit_service import AuditService
from app.services.session_service import SessionService
from app.services.turns import readable_turn


class TagService:
    def __init__(
        self,
        *,
        tags: TagRepositoryProtocol,
        messages: MessageRepositoryProtocol,
        annotations: AnnotationReaderProtocol,
        session_service: SessionService,
        audit: AuditService,
        uow: UnitOfWork,
    ) -> None:
        self._tags = tags
        self._messages = messages
        self._annotations = annotations
        self._session_service = session_service
        self._audit = audit
        self._uow = uow

    # --------------------------------------------------------------- reads --
    async def vocabulary(
        self, actor: User, params: PageParams, *, search: str | None = None
    ) -> Page[TagRead]:
        """The caller's own tags, alphabetically."""
        rows, total = await self._tags.page_for_owner(
            ConversationAccessPolicy.vocabulary_owner(actor), params, search=search
        )
        return Page[TagRead].build(
            items=[TagRead.model_validate(row) for row in rows], params=params, total_items=total
        )

    # -------------------------------------------------------------- writes --
    async def create(self, data: TagCreate, actor: User, context: RequestContext) -> TagRead:
        """Add a tag to the caller's vocabulary; a name already in it is a 409."""
        tag = await self._tags.try_add(
            owner_id=ConversationAccessPolicy.vocabulary_owner(actor),
            name=data.name,
            color=data.color,
        )
        if tag is None:
            raise ConflictError(
                f"You already have a tag named {data.name!r} (names ignore case).",
                code="TAG_NAME_TAKEN",
            )
        await self._audit.record(
            action=AuditAction.TAG_CREATED,
            context=context,
            actor_id=actor.id,
            entity_type="tag",
            entity_id=tag.id,
            changes={"color": tag.color.value},
        )
        await self._uow.commit()
        return TagRead.model_validate(tag)

    async def replace_on_message(
        self,
        message_id: uuid.UUID,
        data: MessageTagsUpdate,
        actor: User,
        context: RequestContext,
    ) -> MessageTags:
        """Set the caller's tags on a turn to exactly ``data.tag_ids``.

        Every id must be one of the caller's own tags; otherwise nothing changes
        and the answer is 422 ``UNKNOWN_TAGS``, naming each offending position.
        An id that does not exist and one in someone else's vocabulary are
        refused alike, so the endpoint reveals nothing about other vocabularies.
        """
        message = await readable_turn(
            self._messages, self._session_service, message_id, actor, lock=True
        )
        replacement = await self._tags.replace_on_message(
            message_id=message.id,
            owner_id=ConversationAccessPolicy.vocabulary_owner(actor),
            tag_ids=data.tag_ids,
        )
        unknown = [
            index for index, tag_id in enumerate(data.tag_ids) if tag_id not in replacement.owned
        ]
        if unknown:
            await self._uow.rollback()
            raise ValidationFailedError(
                "Every tag must be one of your own tags.",
                code="UNKNOWN_TAGS",
                errors=[
                    {
                        "field": f"body.tag_ids.{index}",
                        "message": "not one of your tags",
                        "type": "unknown_tag",
                    }
                    for index in unknown
                ],
            )

        # Read the result under the same lock, before it is released, so the
        # answer is exactly the state this request left — in the same
        # transaction, rather than paying for another.
        summary = (await self._annotations.summaries([message.id])).get(message.id)
        if replacement.added or replacement.removed:
            await self._audit.record(
                action=AuditAction.MESSAGE_TAGGED,
                context=context,
                actor_id=actor.id,
                entity_type="message",
                entity_id=message.id,
                changes={
                    "session_id": str(message.session_id),
                    "added": [str(tag_id) for tag_id in replacement.added],
                    "removed": [str(tag_id) for tag_id in replacement.removed],
                },
            )
            await self._uow.commit()
        return MessageTags(message_id=message.id, tags=applied_tags(summary))


def applied_tags(summary: AnnotationSummary | None) -> list[AppliedTag]:
    """The wire shape of a turn's tags, from the annotation read."""
    if summary is None:
        return []
    return [
        AppliedTag(
            id=row.tag_id,
            name=row.name,
            color=row.color,
            tagged_by=Annotator(id=row.tagger_id, full_name=row.tagger_name, role=row.tagger_role),
            tagged_at=row.tagged_at,
        )
        for row in summary.tags
    ]

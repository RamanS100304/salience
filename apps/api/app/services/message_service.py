"""Message use cases — appending to and editing a transcript.

This is the only service in M3 with a genuine concurrency problem, and it is
worth being explicit about what it is.

Appending a message means allocating ``sequence_no`` (read the current maximum,
write one more) and maintaining ``conversation_sessions.message_count`` (read it,
write one more). Both are read-modify-write cycles over the same session. Two
concurrent appends that both read ``max = 7`` will both try to write 8; one gets
a unique-constraint violation and a 500, or worse, both succeed against a schema
without the constraint and the transcript quietly gains two "message 8"s.

The fix is a row lock on the *parent session*, taken before anything is read.
Locking the parent rather than the messages is what makes it work at all: the
number being allocated has no row yet, so there is nothing in ``messages`` to
lock. Appends to one session queue behind each other; appends to different
sessions never contend.

``Idempotency-Key`` is checked *inside* that lock for the same reason — a
duplicate check that races the insert it is protecting is not a check.

**M4 additions.** The transcript now carries each turn's latest analysis, read
through ``PredictionReaderProtocol`` — one extra query per slice, not one per
message. And ``bulk_append`` accepts an ``Idempotency-Key``, closing the gap
M3b found: an import chunk whose response was lost can now be retried.

**M5a additions.** Each transcript turn also carries its tags and its live note
count, read through ``AnnotationReaderProtocol`` in one more statement per
slice — so the analysis workspace needs no request per turn to draw them.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from app.core.context import RequestContext
from app.core.exceptions import ConflictError, NotFoundError
from app.core.pagination import CursorPage, CursorParams
from app.models.audit_log import AuditAction
from app.models.message import Message
from app.models.user import User
from app.repositories.protocols import (
    AnnotationReaderProtocol,
    ConversationSessionRepositoryProtocol,
    MessageRepositoryProtocol,
    PredictionReaderProtocol,
)
from app.repositories.unit_of_work import UnitOfWork
from app.schemas.analysis import PredictionRead, TranscriptMessage
from app.schemas.message import (
    MessageBulkCreate,
    MessageBulkResult,
    MessageCreate,
    MessageRead,
    MessageUpdate,
)
from app.services.audit_service import AuditService
from app.services.session_service import SessionService
from app.services.tag_service import applied_tags


@dataclass(frozen=True, slots=True)
class AppendResult:
    """A created — or replayed — message.

    ``replayed`` is what lets the endpoint answer 200 instead of 201 for a
    retry. The distinction matters to a client deciding whether to append a row
    to a list it is already showing.
    """

    message: MessageRead
    replayed: bool


@dataclass(frozen=True, slots=True)
class BulkAppendResult:
    """An import — or the replay of one.

    ``replayed`` lets the endpoint answer 200 rather than 201 when the
    ``Idempotency-Key`` had already been spent on this exact import.
    """

    result: MessageBulkResult
    replayed: bool


class MessageService:
    def __init__(
        self,
        messages: MessageRepositoryProtocol,
        sessions: ConversationSessionRepositoryProtocol,
        session_service: SessionService,
        audit: AuditService,
        uow: UnitOfWork,
        *,
        predictions: PredictionReaderProtocol,
        annotations: AnnotationReaderProtocol,
    ) -> None:
        self._messages = messages
        self._sessions = sessions
        self._session_service = session_service
        self._audit = audit
        self._uow = uow
        self._predictions = predictions
        self._annotations = annotations

    # --------------------------------------------------------------- reads --
    async def list_transcript(
        self, session_id: uuid.UUID, actor: User, params: CursorParams
    ) -> CursorPage[TranscriptMessage]:
        """The transcript in reading order, cursor-paginated, with each turn's analysis.

        Authorization happens once, on the parent session, rather than per row.
        Every message in a session shares that session's subject, so a per-row
        check would be the same decision fifty times and would force a join to
        ``persons`` onto the hottest read in the product.

        The analyses are fetched for the whole slice in one query (M4), and the
        tags and note counts in one more (M5a). A turn's analysis and its
        annotations are visible to exactly whoever may read the turn, because
        they are authorized by the same check.
        """
        await self._session_service.get_entity(session_id, actor)
        rows, next_cursor = await self._messages.page_transcript(
            session_id=session_id, params=params
        )
        ids = [row.id for row in rows]
        latest = await self._predictions.latest_for_messages(ids)
        annotations = await self._annotations.summaries(ids)
        items = []
        for row in rows:
            prediction = latest.get(row.id)
            summary = annotations.get(row.id)
            item = TranscriptMessage.model_validate(row)
            if prediction is not None:
                item.analysis = PredictionRead.from_entity(prediction)
            item.tags = applied_tags(summary)
            item.note_count = 0 if summary is None else summary.note_count
            items.append(item)
        return CursorPage[TranscriptMessage].build(
            items=items, limit=params.limit, next_cursor=next_cursor
        )

    async def get(self, message_id: uuid.UUID, actor: User) -> MessageRead:
        return MessageRead.model_validate(await self._get_entity(message_id, actor))

    # -------------------------------------------------------------- writes --
    async def append(
        self,
        session_id: uuid.UUID,
        data: MessageCreate,
        actor: User,
        context: RequestContext,
        *,
        idempotency_key: str | None = None,
    ) -> AppendResult:
        session = await self._session_service.get_entity(session_id, actor)
        await self._session_service.assert_appendable(session, actor)

        await self._sessions.lock(session.id)

        if idempotency_key is not None:
            existing = await self._messages.get_by_idempotency_key(
                session_id=session.id, key=idempotency_key
            )
            if existing is not None:
                return AppendResult(message=MessageRead.model_validate(existing), replayed=True)

        sequence_no = await self._messages.max_sequence_no(session.id) + 1
        message = await self._messages.add(
            Message(
                session_id=session.id,
                sequence_no=sequence_no,
                speaker=data.speaker,
                content=data.content,
                sent_at=data.sent_at or datetime.now(UTC),
                idempotency_key=idempotency_key,
            )
        )
        await self._sessions.adjust_message_count(session.id, 1)

        await self._audit.record(
            action=AuditAction.MESSAGE_CREATED,
            context=context,
            actor_id=actor.id,
            entity_type="message",
            entity_id=message.id,
            # Never the content. The audit trail records that a turn was added
            # to a conversation, not what was said in it — a log that mirrors
            # the message text is a second, unprotected copy of the corpus.
            changes={"session_id": str(session.id), "sequence_no": sequence_no},
        )
        await self._uow.commit()
        return AppendResult(message=MessageRead.model_validate(message), replayed=False)

    async def bulk_append(
        self,
        session_id: uuid.UUID,
        data: MessageBulkCreate,
        actor: User,
        context: RequestContext,
        *,
        idempotency_key: str | None = None,
    ) -> BulkAppendResult:
        """Import a whole transcript under one lock, in one transaction.

        All or nothing. A partially imported conversation is worse than a failed
        import: it looks complete, and nothing in the interface distinguishes a
        transcript that ends at message 40 because it was 40 turns long from one
        that ends there because the import died.

        **Idempotency (ADR-027, extended to imports by ADR-040).** The key is
        stored on the batch's first message, under the same partial unique index
        as a single append's, and checked inside the lock. A replay is verified
        against the turns the key created — same count, same speakers, same
        text, same timestamps where the request gave them — and answered with
        the original range. A key reused for a *different* import is refused
        with 409 rather than answered with someone else's result, because a
        client that reuses a key by mistake must find out, not be told its new
        transcript was saved when it was not.
        """
        session = await self._session_service.get_entity(session_id, actor)
        await self._session_service.assert_appendable(session, actor)

        await self._sessions.lock(session.id)

        if idempotency_key is not None:
            first = await self._messages.get_by_idempotency_key(
                session_id=session.id, key=idempotency_key
            )
            if first is not None:
                return BulkAppendResult(
                    result=await self._replay_import(first, data), replayed=True
                )

        start = await self._messages.max_sequence_no(session.id) + 1
        now = datetime.now(UTC)
        rows = [
            Message(
                session_id=session.id,
                sequence_no=start + offset,
                speaker=item.speaker,
                content=item.content,
                sent_at=item.sent_at or now,
                idempotency_key=idempotency_key if offset == 0 else None,
            )
            for offset, item in enumerate(data.messages)
        ]
        await self._messages.add_all(rows)
        await self._sessions.adjust_message_count(session.id, len(rows))

        await self._audit.record(
            action=AuditAction.MESSAGE_IMPORTED,
            context=context,
            actor_id=actor.id,
            entity_type="conversation_session",
            entity_id=session.id,
            changes={"created": len(rows), "first_sequence_no": start},
        )
        await self._uow.commit()

        live = await self._messages.count_live(session.id)
        return BulkAppendResult(
            result=MessageBulkResult(
                created=len(rows),
                first_sequence_no=start,
                last_sequence_no=start + len(rows) - 1,
                message_count=live,
            ),
            replayed=False,
        )

    async def update(
        self,
        message_id: uuid.UUID,
        data: MessageUpdate,
        actor: User,
        context: RequestContext,
    ) -> MessageRead:
        """Edit a turn.

        ``sequence_no`` is not editable, by omission from ``MessageUpdate``.
        Reordering a transcript would invalidate every prediction, note and
        report that refers to a position, and the correct way to fix a
        mis-ordered import is to delete it and import it again.
        """
        message = await self._get_entity(message_id, actor)
        session = await self._session_service.get_entity(message.session_id, actor)
        await self._session_service.assert_appendable(session, actor)

        changes = data.model_dump(exclude_unset=True)
        if not changes:
            return MessageRead.model_validate(message)

        await self._messages.update(message, **changes)
        await self._audit.record(
            action=AuditAction.MESSAGE_UPDATED,
            context=context,
            actor_id=actor.id,
            entity_type="message",
            entity_id=message.id,
            changes={"fields": sorted(changes)},
        )
        await self._uow.commit()
        return MessageRead.model_validate(message)

    async def delete(self, message_id: uuid.UUID, actor: User, context: RequestContext) -> None:
        """Soft delete one turn and correct the session's counter.

        The counter is recomputed from a live count rather than decremented.
        The exact number is one query away and already inside the lock, and a
        decrement is a second opportunity to be wrong about a value the
        database can simply be asked for.
        """
        message = await self._get_entity(message_id, actor)
        session = await self._session_service.get_entity(message.session_id, actor)
        await self._session_service.assert_appendable(session, actor)

        await self._sessions.lock(session.id)
        await self._messages.soft_delete(message)
        await self._sessions.recount_messages(
            session.id, await self._messages.count_live(session.id)
        )

        await self._audit.record(
            action=AuditAction.MESSAGE_DELETED,
            context=context,
            actor_id=actor.id,
            entity_type="message",
            entity_id=message.id,
            changes={"session_id": str(session.id), "sequence_no": message.sequence_no},
        )
        await self._uow.commit()

    # ----------------------------------------------------------- internals --
    async def _replay_import(self, first: Message, data: MessageBulkCreate) -> MessageBulkResult:
        """Answer a replayed import with the range the original request created.

        The original import's extent is recovered from ``created_at``: every row
        one import writes shares it, because the column defaults to ``now()``
        and PostgreSQL's ``now()`` is the start time of the *transaction*, not of
        the statement. One row beyond the request's length is read, so a replay
        that is a prefix of a longer import is caught as well as one that runs
        past the end of a shorter one.

        ``message_count`` is the conversation's count *now*, not at the time of
        the original request — it is the number a client refreshing its header
        wants, and the original is not recoverable without storing responses.
        """
        following = await self._messages.get_range(
            session_id=first.session_id,
            first_sequence_no=first.sequence_no,
            count=len(data.messages) + 1,
        )
        stored = [row for row in following if row.created_at == first.created_at]
        if not _is_same_import(stored, data):
            raise ConflictError(
                "This Idempotency-Key was already used for a different import in this "
                "conversation. Use a new key for a new import.",
                code="IDEMPOTENCY_KEY_REUSED",
            )
        return MessageBulkResult(
            created=len(stored),
            first_sequence_no=first.sequence_no,
            last_sequence_no=first.sequence_no + len(stored) - 1,
            message_count=await self._messages.count_live(first.session_id),
        )

    async def _get_entity(self, message_id: uuid.UUID, actor: User) -> Message:
        """Resolve a message the caller may read.

        Authorization is delegated to the parent session, which delegates to the
        subject. Any of the three being absent or out of scope produces the same
        404 — an identifier that is real but not yours must be indistinguishable
        from one that does not exist (``NotFoundError.for_entity``).
        """
        message = await self._messages.get(message_id)
        if message is None:
            raise NotFoundError.for_entity("Message", message_id)
        await self._session_service.get_entity(message.session_id, actor)
        return message


def _is_same_import(stored: list[Message], requested: MessageBulkCreate) -> bool:
    """Whether ``stored`` is what ``requested`` would have created.

    A ``sent_at`` the request left out was filled with the time of the original
    import, so only timestamps the request actually carries are compared.
    """
    if len(stored) != len(requested.messages):
        return False
    for row, item in zip(stored, requested.messages, strict=True):
        if row.speaker != item.speaker or row.content != item.content:
            return False
        if item.sent_at is not None and row.sent_at != item.sent_at:
            return False
    return True

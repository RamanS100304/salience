"""The demo dataset: three subjects over twelve weeks, for the dashboard (M6).

``python -m app.db.seed --demo``. Opt-in, because it writes conversations, not
only accounts, and refused in production like the accounts themselves.

**Everything goes through the services**, as a person using the app would:
subjects, conversations and turns are created by ``PersonService``,
``SessionService`` and ``MessageService``, and every subject turn is analysed by
``AnalysisService`` through the configured provider. Nothing writes a
prediction directly, so the dashboard shows exactly what the mock said about
these words, and the dataset stays correct if the provider is swapped.

**Owned by the seeded Researcher** (Rita), so an Admin and the Reviewer see it
too and a second Researcher does not, which is what the acceptance checklist
exercises.

**Spread over time in India's zone** (``DEMO_ZONE``): each conversation is placed
at a local wall-clock time, a number of days ago, so the trend has twelve weeks
to draw and one conversation starts at 01:30 local time — the evening before in
UTC — which is how the checklist shows days drawn in the reader's zone.

**Idempotent.** A complete dataset is left alone. A run that stopped part-way
is reported, not repaired or duplicated: delete the ``Demo`` subjects in the
app and run it again (``demo_state``).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from enum import StrEnum
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.registry import build_pipeline
from app.core.config import Settings
from app.core.context import SYSTEM_CONTEXT
from app.core.enums import SessionChannel, SessionStatus, Speaker
from app.models.user import User
from app.repositories.annotation_repository import AnnotationRepository
from app.repositories.audit_repository import AuditRepository
from app.repositories.message_repository import MessageRepository
from app.repositories.model_version_repository import ModelVersionRepository
from app.repositories.person_repository import PersonRepository
from app.repositories.prediction_repository import PredictionRepository
from app.repositories.session_repository import ConversationSessionRepository
from app.repositories.unit_of_work import SqlAlchemyUnitOfWork
from app.repositories.user_repository import UserRepository
from app.schemas.conversation_session import ConversationSessionCreate, ConversationSessionUpdate
from app.schemas.message import MessageBulkCreate, MessageCreate
from app.schemas.person import PersonCreate
from app.services.analysis_service import AnalysisService
from app.services.audit_service import AuditService
from app.services.message_service import MessageService
from app.services.person_service import PersonService
from app.services.session_service import SessionService

DEMO_ZONE = "Asia/Kolkata"
DEMO_OWNER_EMAIL = "researcher@salience.example.com"
#: Minutes between consecutive turns of one conversation.
TURN_GAP_MINUTES = 3

_COUNSELLOR = (
    "Thank you for telling me.",
    "How long has it felt like that?",
    "What helped, even a little?",
    "That sounds really hard.",
    "What would you like to focus on next?",
)


@dataclass(frozen=True, slots=True)
class DemoConversation:
    title: str
    days_ago: int
    local_time: time
    subject_turns: tuple[str, ...]
    #: An ongoing conversation is left ACTIVE; every other one is closed.
    closed: bool = True
    #: Leave the last subject turn unanalysed, so "awaiting" is not always 0.
    leave_last_unanalysed: bool = False


@dataclass(frozen=True, slots=True)
class DemoSubject:
    code: str
    description: str
    conversations: tuple[DemoConversation, ...]


DEMO_SUBJECTS: tuple[DemoSubject, ...] = (
    DemoSubject(
        code="Demo A",
        description="Demo subject (seed --demo): risk falls over twelve weeks.",
        conversations=(
            DemoConversation(
                "Demo — Intake",
                82,
                time(21, 10),
                (
                    "I feel trapped and hopeless, like a burden to everyone, and it is unbearable.",
                    "I feel worthless and trapped and I just want to disappear.",
                    "I can't stop crying, I feel broken and ashamed and lonely.",
                    "Everything is pointless, I feel hopeless and completely trapped.",
                    "Sometimes I feel trapped, but my sister checks in on me.",
                ),
            ),
            DemoConversation(
                "Demo — Week 3 check-in",
                61,
                time(20, 30),
                (
                    "I feel hopeless again, nothing helps and I'm exhausted.",
                    "I feel numb and empty, like I'm disappearing.",
                    "I've been isolating and I feel worthless.",
                    "I talked to my mum and she really helped.",
                    "I went for a walk and called my sister.",
                ),
            ),
            DemoConversation(
                "Demo — Month 2 review",
                33,
                time(19, 45),
                (
                    "Work is stressful but I'm managing with my plan.",
                    "I started therapy again and I feel hopeful about it.",
                    "I feel sad and lonely since moving to the new city.",
                    "My friends have been supportive and I am grateful, things might get better.",
                ),
            ),
            DemoConversation(
                "Demo — Follow-up",
                6,
                time(18, 20),
                (
                    "Today was a good day. I laughed with my friends and felt calm.",
                    "I slept well and feel rested and happy this morning.",
                    "I'm proud of myself, I finished the project and celebrated.",
                    "I made dinner and watched a film.",
                ),
            ),
        ),
    ),
    DemoSubject(
        code="Demo B",
        description="Demo subject (seed --demo): risk rises over twelve weeks.",
        conversations=(
            DemoConversation(
                "Demo — First session",
                75,
                time(11, 0),
                (
                    "Today was okay, I went to work and came home.",
                    "I made dinner and watched a film.",
                    "Work is stressful but I'm managing with my plan.",
                    "I'm worried I'll fail the exam and let everyone down.",
                ),
            ),
            DemoConversation(
                "Demo — Late-night call",
                47,
                time(1, 30),
                (
                    "I'm anxious all the time, my thoughts keep racing at night.",
                    "I panicked on the train and had to get off.",
                    "I've been sleepless and anxious and I feel like a failure.",
                    "I'm scared about tomorrow, my chest is tight and I can't sleep.",
                ),
            ),
            DemoConversation(
                "Demo — Escalation",
                20,
                time(22, 40),
                (
                    "I feel hopeless again, nothing helps and I'm exhausted.",
                    "I'm a burden, I feel useless and helpless and so alone.",
                    "It's unbearable, I feel empty and numb and I'm exhausted all the time.",
                    "I want to disappear, everything feels pointless.",
                ),
            ),
            DemoConversation(
                "Demo — Safety follow-up",
                2,
                time(23, 50),
                (
                    "I feel trapped and exhausted, there is no way out of this.",
                    "Sometimes I feel trapped, but my sister checks in on me.",
                    "I talked to my mum and she really helped.",
                ),
                closed=False,
            ),
        ),
    ),
    DemoSubject(
        code="Demo C",
        description="Demo subject (seed --demo): risk moves up and down.",
        conversations=(
            DemoConversation(
                "Demo — Intake",
                68,
                time(16, 0),
                (
                    "I'm angry that nobody listens, it's unfair and I hate it.",
                    "I'm furious with my manager, I could scream.",
                    "I miss my grandmother so much, I cried all evening.",
                    "I went for a walk and called my sister.",
                ),
            ),
            DemoConversation(
                "Demo — Check-in",
                40,
                time(17, 15),
                (
                    "I feel sad and lonely since moving to the new city.",
                    "I can't stop crying, I feel broken and ashamed and lonely.",
                    "My friends have been supportive and I am grateful, things might get better.",
                ),
            ),
            DemoConversation(
                "Demo — Morning session",
                26,
                time(9, 30),
                (
                    "I slept well and feel rested and happy this morning.",
                    "I'm furious with my manager, I could scream.",
                    "I'm worried I'll fail the exam and let everyone down.",
                ),
            ),
            DemoConversation(
                "Demo — Review",
                12,
                time(20, 0),
                (
                    "I feel numb and empty, like I'm disappearing.",
                    "I've been isolating and I feel worthless.",
                    "I started therapy again and I feel hopeful about it.",
                ),
                closed=False,
                leave_last_unanalysed=True,
            ),
        ),
    ),
)


def _turns(conversation: DemoConversation, start: datetime) -> list[MessageCreate]:
    """Subject turns with a counsellor's reply between them, a few minutes apart."""
    turns: list[MessageCreate] = []
    for index, text in enumerate(conversation.subject_turns):
        if index:
            turns.append(
                MessageCreate(
                    content=_COUNSELLOR[(index - 1) % len(_COUNSELLOR)],
                    speaker=Speaker.COUNSELOR,
                    sent_at=start + timedelta(minutes=TURN_GAP_MINUTES * len(turns)),
                )
            )
        turns.append(
            MessageCreate(
                content=text,
                speaker=Speaker.SUBJECT,
                sent_at=start + timedelta(minutes=TURN_GAP_MINUTES * len(turns)),
            )
        )
    return turns


class DemoState(StrEnum):
    ABSENT = "absent"
    COMPLETE = "complete"
    PARTIAL = "partial"


async def demo_state(session: AsyncSession, owner_id: uuid.UUID) -> DemoState:
    """Whether the dataset is there: none of it, all of it, or part of it.

    Subjects are written in order and each one's conversations before the next,
    so the dataset is complete exactly when the last subject has all of its
    conversations. Anything between is a run that stopped part-way.
    """
    persons = PersonRepository(session)
    present = [
        await persons.get_by_code(owner_id=owner_id, code=subject.code) for subject in DEMO_SUBJECTS
    ]
    if not any(present):
        return DemoState.ABSENT
    last = present[-1]
    if last is not None:
        sessions, _ = await persons.counts_for(last.id)
        if sessions == len(DEMO_SUBJECTS[-1].conversations):
            return DemoState.COMPLETE
    return DemoState.PARTIAL


class _Services:
    """The services one unit of work needs, wired as ``api/deps.py`` wires them."""

    def __init__(self, session: AsyncSession, settings: Settings) -> None:
        audit = AuditService(AuditRepository(session))
        uow = SqlAlchemyUnitOfWork(session)
        persons = PersonRepository(session)
        sessions = ConversationSessionRepository(session)
        self.messages = MessageRepository(session)
        predictions = PredictionRepository(session)
        self.person = PersonService(persons=persons, audit=audit, uow=uow)
        self.session = SessionService(sessions=sessions, persons=persons, audit=audit, uow=uow)
        self.message = MessageService(
            messages=self.messages,
            sessions=sessions,
            session_service=self.session,
            audit=audit,
            uow=uow,
            predictions=predictions,
            annotations=AnnotationRepository(session),
        )
        self.analysis = AnalysisService(
            messages=self.messages,
            session_service=self.session,
            predictions=predictions,
            model_versions=ModelVersionRepository(session),
            # The mock's latency makes loading states visible in the app; a
            # seed has no screen to show them on.
            pipeline=build_pipeline(settings.model_copy(update={"AI_MOCK_LATENCY_MS": 0})),
            audit=audit,
            uow=uow,
        )


async def _owner(session: AsyncSession, owner_id: uuid.UUID) -> User:
    owner = await UserRepository(session).get_with_settings(owner_id)
    if owner is None:  # pragma: no cover - checked by the caller
        raise LookupError(f"user {owner_id} disappeared")
    return owner


async def seed_demo(
    session_factory: async_sessionmaker[AsyncSession],
    owner_id: uuid.UUID,
    settings: Settings,
    *,
    now: datetime | None = None,
) -> int:
    """Write the dataset as ``owner_id``, and return how many turns were analysed.

    Turns are analysed in a database session of their own, not the one that
    imported them: the import leaves the new rows in that session's identity
    map without their conversation loaded, and the analysis resolves a turn
    with its conversation (``services/turns.readable_turn``).
    """
    zone = ZoneInfo(DEMO_ZONE)
    today = (now or datetime.now(UTC)).astimezone(zone).date()
    analysed = 0
    for subject in DEMO_SUBJECTS:
        async with session_factory() as db:
            owner = await _owner(db, owner_id)
            services = _Services(db, settings)
            person = await services.person.create(
                PersonCreate(code=subject.code, description=subject.description),
                owner,
                SYSTEM_CONTEXT,
            )
            written: list[tuple[DemoConversation, uuid.UUID, list[uuid.UUID], datetime]] = []
            for conversation in subject.conversations:
                start = datetime.combine(
                    today - timedelta(days=conversation.days_ago), conversation.local_time, zone
                )
                turns = _turns(conversation, start)
                created = await services.session.create(
                    ConversationSessionCreate(
                        person_id=person.id,
                        title=conversation.title,
                        channel=SessionChannel.TRANSCRIPT,
                        status=SessionStatus.ACTIVE,
                        started_at=start,
                    ),
                    owner,
                    SYSTEM_CONTEXT,
                )
                imported = await services.message.bulk_append(
                    created.id, MessageBulkCreate(messages=turns), owner, SYSTEM_CONTEXT
                )
                rows = await services.messages.get_range(
                    session_id=created.id,
                    first_sequence_no=imported.result.first_sequence_no,
                    count=imported.result.created,
                )
                subject_ids = [row.id for row in rows if row.speaker is Speaker.SUBJECT]
                if conversation.leave_last_unanalysed:
                    subject_ids = subject_ids[:-1]
                last_sent = turns[-1].sent_at or start
                written.append((conversation, created.id, subject_ids, last_sent))

        for conversation, conversation_id, subject_ids, last_sent in written:
            async with session_factory() as db:
                owner = await _owner(db, owner_id)
                services = _Services(db, settings)
                for message_id in subject_ids:
                    await services.analysis.analyse_message(message_id, owner, SYSTEM_CONTEXT)
                    analysed += 1
                if conversation.closed:
                    await services.session.update(
                        conversation_id,
                        ConversationSessionUpdate(
                            status=SessionStatus.CLOSED, ended_at=last_sent + timedelta(minutes=2)
                        ),
                        owner,
                        SYSTEM_CONTEXT,
                    )
            print(f"  {subject.code:<7} {conversation.title:<28} {len(subject_ids)} turns analysed")
    return analysed

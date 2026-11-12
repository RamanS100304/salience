"""What a search *is*: scope, threshold, zone, sort and shaping (M8, ADR-076).

The repository is a fake that records the criteria it was given, so these
rules are tested without a database.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from app.core.enums import ReviewState, SearchSort
from app.core.exceptions import ValidationFailedError
from app.core.ids import uuid7
from app.core.pagination import PageParams
from app.core.permissions import Role
from app.models.user_settings import UserSettings
from app.repositories.protocols import (
    MessageHitRow,
    MessageSearchCriteria,
    QuickSearchRows,
    SearchFacetRows,
    SearchTagRow,
)
from app.services.search_service import (
    MessageSearchRequest,
    SearchService,
    matches_inside_words,
    normalise_text,
)
from app.services.search_snippet import MATCH_CLOSE, MATCH_OPEN
from tests.factories.conversation_builders import make_user


def hit(**overrides: object) -> MessageHitRow:
    values: dict[str, object] = {
        "message_id": uuid7(),
        "session_id": uuid7(),
        "person_id": uuid7(),
        "person_code": "P1",
        "session_title": "Night call",
        "sequence_no": 3,
        "speaker": "SUBJECT",
        "sent_at": datetime(2026, 9, 10, 16, 30, tzinfo=UTC),
        "headline": f"I feel {MATCH_OPEN}trapped{MATCH_CLOSE}",
        "risk_level": "High",
        "risk_confidence": Decimal("0.6100"),
        "primary_emotion": "Despair",
        "emotion_confidence": Decimal("0.5000"),
        "note_count": 0,
        "tags": (SearchTagRow(name="follow-up", color="BLUE"),),  # type: ignore[arg-type]
    }
    values.update(overrides)
    return MessageHitRow(**values)  # type: ignore[arg-type]


class FakeSearch:
    def __init__(self) -> None:
        self.criteria: list[MessageSearchCriteria] = []
        self.rows: list[MessageHitRow] = [hit()]

    async def messages(
        self, criteria: MessageSearchCriteria, *, offset: int, limit: int
    ) -> tuple[list[MessageHitRow], int]:
        self.criteria.append(criteria)
        return self.rows, 41

    async def quick(self, criteria: MessageSearchCriteria, *, limit: int) -> QuickSearchRows:
        self.criteria.append(criteria)
        return QuickSearchRows(
            people=(), conversations=(), messages=tuple(self.rows), message_total=1
        )

    async def facets(self, *, owner_id: uuid.UUID | None, caller_id: uuid.UUID) -> SearchFacetRows:
        return SearchFacetRows(authors=(), tags=())


def researcher(threshold: float = 0.7, zone: str = "Asia/Kolkata") -> object:
    user = make_user(role=Role.RESEARCHER)
    user.settings = UserSettings(user_id=user.id, timezone=zone, high_risk_threshold=threshold)
    return user


@pytest.fixture
def fake() -> FakeSearch:
    return FakeSearch()


async def run(fake: FakeSearch, request: MessageSearchRequest, actor: object | None = None):  # type: ignore[no-untyped-def]
    return await SearchService(fake).messages(
        request,
        PageParams(page=2, page_size=10),
        actor or researcher(),  # type: ignore[arg-type]
    )


class TestTheWords:
    def test_whitespace_is_one_space_and_blank_is_nothing(self) -> None:
        assert normalise_text("  feel   so\ttrapped \n") == "feel so trapped"
        assert normalise_text(" \t ") is None
        assert normalise_text(None) is None

    @pytest.mark.parametrize(
        ("words", "inside"),
        [
            ("rapp", True),
            ("so trapped", True),
            ("am", False),
            ('"give up"', False),
            ("sleep -pills", False),
            ("sleep or pills", False),
            ("orange", True),
            (None, False),
        ],
    )
    def test_only_plain_text_matches_inside_words(self, words: str | None, inside: bool) -> None:
        assert matches_inside_words(words) is inside


class TestTheCriteria:
    async def test_a_researcher_searches_their_own_with_their_threshold(
        self, fake: FakeSearch
    ) -> None:
        actor = researcher(threshold=0.8)
        await run(fake, MessageSearchRequest(q=" trapped "), actor)
        (criteria,) = fake.criteria
        assert criteria.owner_id == actor.id  # type: ignore[attr-defined]
        assert criteria.caller_id == actor.id  # type: ignore[attr-defined]
        assert (criteria.text, criteria.partial) == ("trapped", True)
        assert criteria.threshold == Decimal("0.8")
        assert criteria.sort is SearchSort.RELEVANCE

    @pytest.mark.parametrize("role", [Role.ADMIN, Role.REVIEWER])
    async def test_admin_and_reviewer_search_everyone(self, fake: FakeSearch, role: Role) -> None:
        actor = make_user(role=role)
        await run(fake, MessageSearchRequest(q="x y z"), actor)
        assert fake.criteria[0].owner_id is None

    async def test_relevance_without_words_is_newest(self, fake: FakeSearch) -> None:
        body = await run(fake, MessageSearchRequest(sort=SearchSort.RELEVANCE, risk=("High",)))
        assert fake.criteria[0].sort is SearchSort.NEWEST
        assert body.search.sort is SearchSort.NEWEST

    async def test_days_become_instants_in_the_readers_zone(self, fake: FakeSearch) -> None:
        body = await run(
            fake,
            MessageSearchRequest(
                start_date=date(2026, 9, 12), end_date=date(2026, 9, 12), timezone="Asia/Calcutta"
            ),
        )
        criteria = fake.criteria[0]
        assert criteria.start == datetime(2026, 9, 11, 18, 30, tzinfo=UTC)
        assert criteria.end == datetime(2026, 9, 12, 18, 30, tzinfo=UTC)
        assert body.search.timezone == "Asia/Kolkata"

    async def test_with_no_zone_the_accounts_applies(self, fake: FakeSearch) -> None:
        body = await run(
            fake, MessageSearchRequest(start_date=date(2026, 9, 1)), researcher(zone="UTC")
        )
        assert fake.criteria[0].start == datetime(2026, 9, 1, tzinfo=UTC)
        assert fake.criteria[0].end is None
        assert body.search.timezone == "UTC"

    async def test_values_are_deduplicated_and_tags_by_case(self, fake: FakeSearch) -> None:
        author = uuid7()
        await run(
            fake,
            MessageSearchRequest(
                risk=("High", "High"),
                authors=(author, author),
                tags=(" Follow-up ", "FOLLOW-UP", "sleep"),
                review=ReviewState.AWAITING,
            ),
        )
        criteria = fake.criteria[0]
        assert criteria.risk == ("High",)
        assert criteria.authors == (author,)
        assert criteria.tags == ("Follow-up", "sleep")
        assert criteria.review is ReviewState.AWAITING

    @pytest.mark.parametrize(
        ("request_", "code"),
        [
            (
                MessageSearchRequest(start_date=date(2026, 9, 2), end_date=date(2026, 9, 1)),
                "INVALID_DATE_RANGE",
            ),
            (MessageSearchRequest(timezone="Mars/Olympus"), "INVALID_TIMEZONE"),
            (MessageSearchRequest(tags=("",)), "VALIDATION_FAILED"),
            (
                MessageSearchRequest(authors=tuple(uuid7() for _ in range(21))),
                "SEARCH_TOO_MANY_VALUES",
            ),
        ],
    )
    async def test_what_cannot_be_searched(
        self, fake: FakeSearch, request_: MessageSearchRequest, code: str
    ) -> None:
        with pytest.raises(ValidationFailedError) as raised:
            await run(fake, request_)
        assert raised.value.code == code
        assert fake.criteria == []


class TestTheShape:
    async def test_a_hit_carries_its_analysis_snippet_and_tags(self, fake: FakeSearch) -> None:
        body = await run(fake, MessageSearchRequest(q="trapped"))
        (item,) = body.items
        assert [(p.text, p.match) for p in item.snippet] == [("I feel ", False), ("trapped", True)]
        assert item.analysis is not None
        assert (item.analysis.risk_level, item.analysis.risk_confidence) == ("High", 0.61)
        assert [(t.name, t.color) for t in item.tags] == [("follow-up", "BLUE")]
        assert (body.meta.page, body.meta.total_items, body.meta.total_pages) == (2, 41, 5)
        assert body.high_risk_threshold == 0.7

    async def test_an_unanalysed_hit_has_no_analysis(self, fake: FakeSearch) -> None:
        fake.rows = [
            hit(
                risk_level=None, risk_confidence=None, primary_emotion=None, emotion_confidence=None
            )
        ]
        (item,) = (await run(fake, MessageSearchRequest(q="trapped"))).items
        assert item.analysis is None

    async def test_quick_search_needs_text(self, fake: FakeSearch) -> None:
        with pytest.raises(ValidationFailedError):
            await SearchService(fake).quick("   ", researcher())  # type: ignore[arg-type]
        body = await SearchService(fake).quick(" so  trapped ", researcher())  # type: ignore[arg-type]
        assert body.q == "so trapped"
        assert fake.criteria[0].text == "so trapped"

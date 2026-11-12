"""Search (M8, ADR-076) against PostgreSQL: words, facets, scope and the page.

Every rating is written by hand (``rate``) so each facet is tested against a
known answer, and the awaiting-review facet is checked against the dashboard's
own count, so the two cannot drift apart.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import text

from app.core.database import get_sessionmaker
from app.core.permissions import Role
from tests.integration import requires_database
from tests.integration.test_analytics_flow import conversation_at, ist, model_versions, note, rate
from tests.integration.test_conversation_flow import actor, make_person

pytestmark = [pytest.mark.integration, requires_database]

SEPTEMBER = {"from": "2026-09-01", "to": "2026-09-30", "tz": "Asia/Kolkata"}


@dataclass
class World:
    owner: dict[str, str]
    owner_id: str
    stranger: dict[str, str]
    reviewer: dict[str, str]
    reviewer_id: str
    admin: dict[str, str]
    person: dict[str, Any]
    session: dict[str, Any]
    turns: list[dict[str, Any]]
    other_person: dict[str, Any]
    other_turns: list[dict[str, Any]]


async def user_id(api: AsyncClient, headers: dict[str, str]) -> str:
    me = await api.get("/auth/me", headers=headers)
    assert me.status_code == 200, me.text
    return str(me.json()["id"])


async def build(api: AsyncClient, tag: str) -> World:
    """Rita-like owner with one person and five turns; a stranger with one of their own."""
    owner = await actor(api, f"search-owner-{tag}@salience.example.com")
    stranger = await actor(api, f"search-stranger-{tag}@salience.example.com")
    reviewer = await actor(api, f"search-reviewer-{tag}@salience.example.com", role=Role.REVIEWER)
    admin = await actor(api, f"search-admin-{tag}@salience.example.com", role=Role.ADMIN)
    versions = await model_versions(f"search-{tag}")

    person = await make_person(api, owner, f"Search {tag}")
    session, turns = await conversation_at(
        api,
        owner,
        person["id"],
        f"Night call {tag}",
        [
            ("SUBJECT", "I feel trapped and exhausted every single night.", ist(10, 22)),
            ("COUNSELOR", "That sounds exhausting. What helps on those nights?", ist(10, 22, 5)),
            ("SUBJECT", "Nothing helps. I keep thinking about the trap I am in.", ist(10, 22, 9)),
            ("SUBJECT", "Talking to my sister helped a little <b>today</b>.", ist(12, 1, 30)),
            ("SUBJECT", "50% of the time I sleep_badly.", ist(14, 9)),
        ],
    )
    await rate(turns[0]["id"], "High", 0.92, "Despair", versions=versions)
    await rate(turns[2]["id"], "High", 0.61, "Despair", versions=versions)  # uncertain
    await rate(turns[3]["id"], "Low", 0.88, "Hope", versions=versions)
    await rate(turns[4]["id"], "Medium", 0.75, "Anxiety", versions=versions)

    other_person = await make_person(api, stranger, f"Elsewhere {tag}")
    _, other_turns = await conversation_at(
        api,
        stranger,
        other_person["id"],
        f"Other call {tag}",
        [("SUBJECT", "I feel trapped too, in someone else's study.", ist(11, 10))],
    )
    await rate(other_turns[0]["id"], "High", 0.95, "Fear", versions=versions)
    return World(
        owner=owner,
        owner_id=await user_id(api, owner),
        stranger=stranger,
        reviewer=reviewer,
        reviewer_id=await user_id(api, reviewer),
        admin=admin,
        person=person,
        session=session,
        turns=turns,
        other_person=other_person,
        other_turns=other_turns,
    )


async def search(api: AsyncClient, headers: dict[str, str], **params: Any) -> dict[str, Any]:
    response = await api.get("/search/messages", params=params, headers=headers)
    assert response.status_code == 200, response.text
    return dict(response.json())


def ids(body: dict[str, Any]) -> list[str]:
    return [item["message_id"] for item in body["items"]]


def marked(item: dict[str, Any]) -> list[str]:
    return [part["text"] for part in item["snippet"] if part["match"]]


# --------------------------------------------------------------------- words --
class TestWords:
    async def test_whole_words_are_stemmed_and_marked(self, api: AsyncClient) -> None:
        w = await build(api, "stem")
        body = await search(api, w.owner, q="trap")

        # "trapped" and "trap" share a stem; the counsellor's turn has neither.
        assert set(ids(body)) == {w.turns[0]["id"], w.turns[2]["id"]}
        assert body["search"]["sort"] == "relevance"
        assert body["meta"]["total_items"] == 2
        for item in body["items"]:
            assert marked(item) in (["trapped"], ["trap"])
            assert item["person_code"] == w.person["code"]
            assert item["session_title"] == w.session["title"]

    async def test_three_characters_match_inside_words(self, api: AsyncClient) -> None:
        w = await build(api, "partial")
        body = await search(api, w.owner, q="xhaust")

        # "exhausted" (a subject) and "exhausting" (the counsellor): every speaker.
        assert set(ids(body)) == {w.turns[0]["id"], w.turns[1]["id"]}
        assert {item["speaker"] for item in body["items"]} == {"SUBJECT", "COUNSELOR"}
        assert all(marked(item) == ["xhaust"] for item in body["items"])

    async def test_two_characters_match_whole_words_only(self, api: AsyncClient) -> None:
        w = await build(api, "short")
        # "am" is a stop word and matches no whole word; inside words it is not tried.
        assert (await search(api, w.owner, q="am"))["meta"]["total_items"] == 0

    async def test_search_syntax_is_not_matched_as_a_fragment(self, api: AsyncClient) -> None:
        w = await build(api, "syntax")
        excluded = await search(api, w.owner, q="helps -sister")
        assert set(ids(excluded)) == {w.turns[1]["id"], w.turns[2]["id"]}
        phrase = await search(api, w.owner, q='"single night"')
        assert ids(phrase) == [w.turns[0]["id"]]
        either = await search(api, w.owner, q="sister or single")
        assert set(ids(either)) == {w.turns[0]["id"], w.turns[3]["id"]}

    async def test_like_metacharacters_are_literal(self, api: AsyncClient) -> None:
        w = await build(api, "literal")
        assert ids(await search(api, w.owner, q="50%")) == [w.turns[4]["id"]]
        # As a LIKE pattern "y_s" would match "my sister"; as text it is not there.
        assert ids(await search(api, w.owner, q="y_s")) == []
        assert ids(await search(api, w.owner, q="sleep_bad")) == [w.turns[4]["id"]]

    async def test_markup_in_a_message_is_text(self, api: AsyncClient) -> None:
        w = await build(api, "markup")
        (item,) = (await search(api, w.owner, q="sister"))["items"]
        assert "<b>today</b>" in "".join(part["text"] for part in item["snippet"])

    async def test_a_long_message_is_cut_around_its_first_match(self, api: AsyncClient) -> None:
        w = await build(api, "window")
        long_text = ("calm " * 120) + "the word lantern appears here " + ("calm " * 120)
        _, (turn,) = await conversation_at(
            api, w.owner, w.person["id"], "Long", [("SUBJECT", long_text, ist(15, 9))]
        )
        (item,) = (await search(api, w.owner, q="lantern"))["items"]
        parts = item["snippet"]
        assert parts[0]["text"].startswith("…") and parts[-1]["text"].endswith("…")
        assert marked(item) == ["lantern"]
        assert len("".join(p["text"] for p in parts)) < 260
        assert item["message_id"] == turn["id"]


# --------------------------------------------------------------------- scope --
class TestScope:
    async def test_each_role_finds_what_it_may_read(self, api: AsyncClient) -> None:
        w = await build(api, "scope")
        mine = set(ids(await search(api, w.owner, q="trapped")))
        theirs = set(ids(await search(api, w.stranger, q="trapped")))
        everyone = set(ids(await search(api, w.admin, q="trapped")))
        reviewer = set(ids(await search(api, w.reviewer, q="trapped")))

        # "trapped" and "trap" share a stem.
        assert mine == {w.turns[0]["id"], w.turns[2]["id"]}
        assert theirs == {w.other_turns[0]["id"]}
        assert mine | theirs <= everyone
        assert everyone == reviewer

    async def test_quick_search_and_facets_follow_the_scope(self, api: AsyncClient) -> None:
        w = await build(api, "quickscope")
        response = await api.get("/search", params={"q": "elsewhere quickscope"}, headers=w.owner)
        assert response.status_code == 200
        assert response.json()["people"] == []

        found = (
            await api.get("/search", params={"q": "Elsewhere quickscope"}, headers=w.stranger)
        ).json()
        assert [p["id"] for p in found["people"]] == [w.other_person["id"]]

        await note(api, w.stranger, w.other_turns[0]["id"], "Seen.")
        stranger_id = await user_id(api, w.stranger)
        facets = (await api.get("/search/facets", headers=w.owner)).json()
        assert all(a["id"] != stranger_id for a in facets["authors"])
        everyone = (await api.get("/search/facets", headers=w.admin)).json()
        assert any(a["id"] == stranger_id for a in everyone["authors"])

    async def test_deleted_messages_conversations_and_people_are_not_found(
        self, api: AsyncClient
    ) -> None:
        w = await build(api, "deleted")
        assert (await api.delete(f"/messages/{w.turns[3]['id']}", headers=w.owner)).status_code in (
            200,
            204,
        )
        assert ids(await search(api, w.owner, q="sister")) == []

        assert (await api.delete(f"/persons/{w.person['id']}", headers=w.owner)).status_code == 204
        assert ids(await search(api, w.owner, q="trapped")) == []
        quick = (await api.get("/search", params={"q": "Night call"}, headers=w.owner)).json()
        assert quick["conversations"] == [] and quick["people"] == []


# -------------------------------------------------------------------- facets --
class TestFacets:
    async def test_risk_emotion_and_uncertain(self, api: AsyncClient) -> None:
        w = await build(api, "risk")
        high = await search(api, w.owner, risk=["High"])
        assert set(ids(high)) == {w.turns[0]["id"], w.turns[2]["id"]}
        assert ids(await search(api, w.owner, risk=["High", "Low"], sort="oldest")) == [
            w.turns[0]["id"],
            w.turns[2]["id"],
            w.turns[3]["id"],
        ]
        assert ids(await search(api, w.owner, emotion=["Hope"])) == [w.turns[3]["id"]]
        # Uncertain is below the reader's threshold, 0.70 by default.
        assert ids(await search(api, w.owner, uncertain="true")) == [w.turns[2]["id"]]

        # Raise the threshold, and the 0.75 Medium becomes uncertain too.
        async with get_sessionmaker()() as db:
            await db.execute(
                text("UPDATE user_settings SET high_risk_threshold = 0.8 WHERE user_id = :id"),
                {"id": uuid.UUID(w.owner_id)},
            )
            await db.commit()
        body = await search(api, w.owner, uncertain="true")
        assert set(ids(body)) == {w.turns[2]["id"], w.turns[4]["id"]}
        assert body["high_risk_threshold"] == 0.8

    async def test_awaiting_review_is_the_dashboards_count(self, api: AsyncClient) -> None:
        w = await build(api, "awaiting")
        # The 0.61 High is below the threshold: uncertain, so not high risk.
        assert ids(await search(api, w.owner, review="awaiting")) == [w.turns[0]["id"]]
        dashboard = await api.get("/analytics/overview", params=SEPTEMBER, headers=w.owner)
        assert dashboard.json()["kpis"]["unreviewed_high_risk"] == 1

        note_id = await note(api, w.reviewer, w.turns[0]["id"], "Called; safe tonight.")
        assert ids(await search(api, w.owner, review="awaiting")) == []
        reviewed = await search(api, w.owner, review="reviewed")
        assert ids(reviewed) == [w.turns[0]["id"]]
        assert reviewed["items"][0]["note_count"] == 1
        dashboard = await api.get("/analytics/overview", params=SEPTEMBER, headers=w.owner)
        assert dashboard.json()["kpis"]["unreviewed_high_risk"] == 0

        # Deleting the note reopens it, here as on the dashboard (ADR-062).
        assert (await api.delete(f"/notes/{note_id}", headers=w.reviewer)).status_code == 204
        assert ids(await search(api, w.owner, review="awaiting")) == [w.turns[0]["id"]]

    async def test_notes_by_someone(self, api: AsyncClient) -> None:
        w = await build(api, "author")
        await note(api, w.reviewer, w.turns[3]["id"], "Good sign.")
        await note(api, w.owner, w.turns[4]["id"], "Ask about sleep.")
        assert ids(await search(api, w.owner, author=[w.reviewer_id])) == [w.turns[3]["id"]]
        both = await search(api, w.owner, author=[w.reviewer_id, w.owner_id])
        assert set(ids(both)) == {w.turns[3]["id"], w.turns[4]["id"]}

        facets = (await api.get("/search/facets", headers=w.owner)).json()
        by_id = {a["id"]: a for a in facets["authors"]}
        assert by_id[w.reviewer_id]["role"] == "REVIEWER"
        assert by_id[w.reviewer_id]["messages"] == 1

    async def test_tags_by_name_across_vocabularies(self, api: AsyncClient) -> None:
        w = await build(api, "tags")

        async def tag(headers: dict[str, str], name: str, color: str, turn: str) -> None:
            made = await api.post("/tags", json={"name": name, "color": color}, headers=headers)
            assert made.status_code in (200, 201), made.text
            put = await api.put(
                f"/messages/{turn}/tags", json={"tag_ids": [made.json()["id"]]}, headers=headers
            )
            assert put.status_code == 200, put.text

        await tag(w.owner, "Follow-up", "BLUE", w.turns[0]["id"])
        await tag(w.reviewer, "follow-up", "PINK", w.turns[3]["id"])

        body = await search(api, w.owner, tag=["FOLLOW-UP"])
        assert set(ids(body)) == {w.turns[0]["id"], w.turns[3]["id"]}
        assert body["search"]["tag"] == ["FOLLOW-UP"]
        facets = (await api.get("/search/facets", headers=w.owner)).json()
        (entry,) = [t for t in facets["tags"] if t["name"].casefold() == "follow-up"]
        # One entry for both vocabularies, in the caller's own colour.
        assert (entry["color"], entry["messages"]) == ("BLUE", 2)

    async def test_days_are_drawn_in_the_readers_zone(self, api: AsyncClient) -> None:
        w = await build(api, "days")
        # Turn 3 was sent at 01:30 on 12 September in India: 11 September in UTC.
        india = await search(
            api, w.owner, **{"from": "2026-09-12", "to": "2026-09-12"}, tz="Asia/Calcutta"
        )
        assert ids(india) == [w.turns[3]["id"]]
        assert india["search"]["timezone"] == "Asia/Kolkata"
        utc = await search(api, w.owner, **{"from": "2026-09-11", "to": "2026-09-11"}, tz="UTC")
        assert ids(utc) == [w.turns[3]["id"]]
        assert ids(await search(api, w.owner, **{"from": "2026-09-14"}, tz="Asia/Kolkata")) == [
            w.turns[4]["id"]
        ]

    async def test_facets_combine_with_words(self, api: AsyncClient) -> None:
        w = await build(api, "combine")
        assert ids(await search(api, w.owner, q="trap", risk=["High"], uncertain="true")) == [
            w.turns[2]["id"]
        ]


# ---------------------------------------------------------------------- page --
class TestThePage:
    async def test_pages_orders_and_a_page_past_the_end(self, api: AsyncClient) -> None:
        w = await build(api, "page")
        newest = await search(api, w.owner, risk=["High", "Medium", "Low"], page_size=2)
        assert newest["meta"]["total_items"] == 4
        assert ids(newest) == [w.turns[4]["id"], w.turns[3]["id"]]
        second = await search(api, w.owner, risk=["High", "Medium", "Low"], page_size=2, page=2)
        assert ids(second) == [w.turns[2]["id"], w.turns[0]["id"]]
        past = await search(api, w.owner, risk=["High", "Medium", "Low"], page_size=2, page=9)
        assert (ids(past), past["meta"]["total_items"]) == ([], 4)
        # With no words, relevance is newest, and the response says so.
        assert (await search(api, w.owner, sort="relevance", risk=["Low"]))["search"]["sort"] == (
            "newest"
        )

    async def test_an_unanalysed_message_has_no_analysis(self, api: AsyncClient) -> None:
        w = await build(api, "unanalysed")
        (item,) = (await search(api, w.owner, q="sounds"))["items"]
        assert item["analysis"] is None and item["tags"] == []

    async def test_the_quick_search(self, api: AsyncClient) -> None:
        w = await build(api, "quick")
        body = (await api.get("/search", params={"q": "  Search   quick "}, headers=w.owner)).json()
        assert body["q"] == "Search quick"
        assert [p["id"] for p in body["people"]] == [w.person["id"]]

        # "helps" and "helped" share a stem.
        words = (await api.get("/search", params={"q": "helps"}, headers=w.owner)).json()
        assert words["message_total"] == 3
        assert {m["message_id"] for m in words["messages"]} == {
            w.turns[1]["id"],
            w.turns[2]["id"],
            w.turns[3]["id"],
        }
        titled = (
            await api.get("/search", params={"q": "night call quick"}, headers=w.owner)
        ).json()
        assert [c["id"] for c in titled["conversations"]] == [w.session["id"]]


class TestRefusals:
    @pytest.mark.parametrize(
        ("path", "params", "code"),
        [
            ("/search", {"q": "   "}, "VALIDATION_FAILED"),
            ("/search/messages", {"from": "2026-09-10", "to": "2026-09-01"}, "INVALID_DATE_RANGE"),
            ("/search/messages", {"tz": "Mars/Olympus"}, "INVALID_TIMEZONE"),
            ("/search/messages", {"tag": ["x" * 41]}, "VALIDATION_FAILED"),
            (
                "/search/messages",
                {"author": [str(uuid.uuid4()) for _ in range(21)]},
                "SEARCH_TOO_MANY_VALUES",
            ),
        ],
    )
    async def test_a_search_that_cannot_be_answered(
        self, api: AsyncClient, path: str, params: dict[str, Any], code: str
    ) -> None:
        headers = await actor(api, f"search-refused-{uuid.uuid4().hex[:8]}@salience.example.com")
        response = await api.get(path, params=params, headers=headers)
        assert response.status_code == 422, response.text
        assert response.json()["code"] == code

    async def test_an_unknown_facet_value_is_refused_by_the_contract(
        self, api: AsyncClient
    ) -> None:
        headers = await actor(api, "search-contract@salience.example.com")
        for params in ({"risk": "Severe"}, {"emotion": "Rage"}, {"review": "done"}):
            response = await api.get("/search/messages", params=params, headers=headers)
            assert response.status_code == 422, response.text

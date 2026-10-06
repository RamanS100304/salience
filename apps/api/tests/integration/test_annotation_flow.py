"""Annotation end to end over HTTP, against a real PostgreSQL (M5a).

What only a real database can prove, and so what this module is for:

* every role, over HTTP — Admin, the owning Researcher, a Reviewer and a second
  Researcher — gets exactly what ADR-044 and ADR-045 say;
* the concurrency rules hold *as races*: eight simultaneous edits of one note,
  eight simultaneous creations of one tag name, eight simultaneous replacements
  of one person's tags on one turn, and two people tagging one turn at once;
* the database itself refuses what the code never asks for: an UPDATE of a note
  revision (the trigger), and a tag applied under someone else's name (the
  composite foreign key);
* the transcript carries every turn's tags and note count;
* no note text and no tag name ever reaches the audit trail.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.core.database import get_engine, get_sessionmaker
from app.core.permissions import Role
from app.models.audit_log import AuditLog
from app.models.reviewer_note import ReviewerNote, ReviewerNoteRevision
from app.models.tag import MessageTag, Tag
from tests.integration import requires_database
from tests.integration.test_analysis_flow import conversation
from tests.integration.test_conversation_flow import actor

pytestmark = [pytest.mark.integration, requires_database]

SECRET = "Mentions a specific plan for Friday; escalate to the clinical lead."
SECRET_TAG = "Imminent risk"


async def count(model: type[Any], *where: Any) -> int:
    async with get_sessionmaker()() as db:
        query = select(func.count()).select_from(model)
        if where:
            query = query.where(*where)
        return int((await db.execute(query)).scalar_one())


class Cast:
    """The four callers §6.3 distinguishes, and one researcher's conversation."""

    owner: dict[str, str]
    second: dict[str, str]
    reviewer: dict[str, str]
    admin: dict[str, str]
    session: dict[str, Any]
    turns: list[dict[str, Any]]

    @classmethod
    async def assemble(cls, api: AsyncClient) -> Cast:
        cast = cls()
        tag = uuid.uuid4().hex[:6]
        cast.owner = await actor(api, f"owner-{tag}@salience.example.com")
        cast.second = await actor(api, f"second-{tag}@salience.example.com")
        cast.reviewer = await actor(api, f"reviewer-{tag}@salience.example.com", role=Role.REVIEWER)
        cast.admin = await actor(api, f"admin-{tag}@salience.example.com", role=Role.ADMIN)
        cast.session, cast.turns = await conversation(
            api,
            cast.owner,
            [
                ("SUBJECT", "I feel trapped and exhausted, there is no way out."),
                ("COUNSELOR", "That sounds exhausting. Can you say more?"),
                ("SUBJECT", "My family has been supportive."),
            ],
        )
        return cast

    @property
    def turn(self) -> str:
        return str(self.turns[0]["id"])


async def write_note(
    api: AsyncClient, headers: dict[str, str], turn: str, body: str = SECRET
) -> Any:
    response = await api.post(f"/messages/{turn}/notes", json={"body": body}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


async def make_tag(
    api: AsyncClient, headers: dict[str, str], name: str, color: str = "SLATE"
) -> str:
    response = await api.post("/tags", json={"name": name, "color": color}, headers=headers)
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


# --------------------------------------------------------------------- notes --
class TestNotesForEveryRole:
    async def test_owner_reviewer_and_admin_annotate_and_read_one_thread(
        self, api: AsyncClient
    ) -> None:
        cast = await Cast.assemble(api)

        written = [
            await write_note(api, headers, cast.turn, f"from {who}")
            for who, headers in (
                ("owner", cast.owner),
                ("reviewer", cast.reviewer),
                ("admin", cast.admin),
            )
        ]

        for headers in (cast.owner, cast.reviewer, cast.admin):
            thread = await api.get(f"/messages/{cast.turn}/notes", headers=headers)
            assert thread.status_code == 200
            body = thread.json()
            assert [n["id"] for n in body["items"]] == [n["id"] for n in written]
            assert body["meta"]["total_items"] == 3
        roles = [n["author"]["role"] for n in written]
        assert roles == ["RESEARCHER", "REVIEWER", "ADMIN"]
        assert "email" not in written[0]["author"]

    async def test_a_second_researcher_gets_the_same_404_as_for_a_turn_that_does_not_exist(
        self, api: AsyncClient
    ) -> None:
        cast = await Cast.assemble(api)

        hidden_read = await api.get(f"/messages/{cast.turn}/notes", headers=cast.second)
        hidden_write = await api.post(
            f"/messages/{cast.turn}/notes", json={"body": "x"}, headers=cast.second
        )
        missing = await api.get(f"/messages/{uuid.uuid4()}/notes", headers=cast.second)

        assert hidden_read.status_code == hidden_write.status_code == missing.status_code == 404
        codes = {r.json()["code"] for r in (hidden_read, hidden_write, missing)}
        assert codes == {"MESSAGE_NOT_FOUND"}

    async def test_only_the_author_or_an_admin_edits_and_deletes(self, api: AsyncClient) -> None:
        cast = await Cast.assemble(api)
        note = await write_note(api, cast.reviewer, cast.turn, "reviewer's view")

        by_owner = await api.patch(
            f"/notes/{note['id']}", json={"body": "owner's view", "revision": 1}, headers=cast.owner
        )
        by_second = await api.patch(
            f"/notes/{note['id']}", json={"body": "x", "revision": 1}, headers=cast.second
        )
        by_admin = await api.patch(
            f"/notes/{note['id']}", json={"body": "moderated", "revision": 1}, headers=cast.admin
        )
        owner_delete = await api.delete(f"/notes/{note['id']}", headers=cast.owner)

        assert (by_owner.status_code, by_owner.json()["code"]) == (403, "NOT_NOTE_AUTHOR")
        assert (by_second.status_code, by_second.json()["code"]) == (404, "NOTE_NOT_FOUND")
        assert by_admin.status_code == 200, by_admin.text
        assert by_admin.json()["author"]["role"] == "REVIEWER"
        assert by_admin.json()["edited_by"]["role"] == "ADMIN"
        assert owner_delete.status_code == 403

        reviewer_delete = await api.delete(f"/notes/{note['id']}", headers=cast.reviewer)
        assert reviewer_delete.status_code == 204

    async def test_a_note_can_be_written_on_a_closed_conversation(self, api: AsyncClient) -> None:
        cast = await Cast.assemble(api)
        closed = await api.patch(
            f"/sessions/{cast.session['id']}", json={"status": "CLOSED"}, headers=cast.owner
        )
        assert closed.status_code == 200

        await write_note(api, cast.reviewer, cast.turn)

    async def test_a_reviewer_cannot_change_the_transcript_it_annotates(
        self, api: AsyncClient
    ) -> None:
        """Annotation needs read reach only; it grants no write reach (ADR-044)."""
        cast = await Cast.assemble(api)
        await write_note(api, cast.reviewer, cast.turn)

        edit = await api.patch(
            f"/messages/{cast.turn}", json={"content": "rewritten"}, headers=cast.reviewer
        )

        assert edit.status_code == 403


class TestEditsKeepTheirHistory:
    async def test_every_replaced_body_is_kept_in_order_with_its_writer(
        self, api: AsyncClient
    ) -> None:
        cast = await Cast.assemble(api)
        note = await write_note(api, cast.reviewer, cast.turn, "v1")
        await api.patch(
            f"/notes/{note['id']}", json={"body": "v2", "revision": 1}, headers=cast.reviewer
        )
        latest = await api.patch(
            f"/notes/{note['id']}", json={"body": "v3", "revision": 2}, headers=cast.admin
        )

        history = await api.get(f"/notes/{note['id']}/revisions", headers=cast.owner)

        assert latest.json()["revision"] == 3
        assert [
            (r["revision"], r["body"], r["written_by"]["role"]) for r in history.json()["items"]
        ] == [
            (1, "v1", "REVIEWER"),
            (2, "v2", "REVIEWER"),
        ]
        thread = (await api.get(f"/messages/{cast.turn}/notes", headers=cast.owner)).json()
        assert thread["items"][0]["body"] == "v3"

    async def test_what_an_edit_returns_is_what_is_read_back(self, api: AsyncClient) -> None:
        """The edit answers from ``RETURNING`` rather than a read-back (ADR-042)."""
        cast = await Cast.assemble(api)
        note = await write_note(api, cast.owner, cast.turn, "v1")
        edited = (
            await api.patch(
                f"/notes/{note['id']}", json={"body": "v2", "revision": 1}, headers=cast.owner
            )
        ).json()

        thread = (await api.get(f"/messages/{cast.turn}/notes", headers=cast.owner)).json()

        assert thread["items"] == [edited]

    async def test_the_database_refuses_to_rewrite_a_revision(self, api: AsyncClient) -> None:
        cast = await Cast.assemble(api)
        note = await write_note(api, cast.owner, cast.turn, "original")
        await api.patch(
            f"/notes/{note['id']}", json={"body": "edited", "revision": 1}, headers=cast.owner
        )

        async with get_sessionmaker()() as db:
            with pytest.raises(DBAPIError) as caught:
                await db.execute(
                    text("UPDATE reviewer_note_revisions SET body = 'forged' WHERE note_id = :id"),
                    {"id": note["id"]},
                )
            await db.rollback()

        assert "can never be modified" in str(caught.value)
        assert getattr(caught.value.orig, "sqlstate", None) == "23001"
        assert await count(ReviewerNoteRevision, ReviewerNoteRevision.body == "original") == 1

    async def test_a_deleted_note_is_hidden_but_kept(self, api: AsyncClient) -> None:
        cast = await Cast.assemble(api)
        note = await write_note(api, cast.owner, cast.turn)

        deleted = await api.delete(f"/notes/{note['id']}", headers=cast.owner)
        thread = (await api.get(f"/messages/{cast.turn}/notes", headers=cast.owner)).json()
        again = await api.delete(f"/notes/{note['id']}", headers=cast.owner)

        assert deleted.status_code == 204
        assert thread["items"] == []
        assert again.status_code == 404
        assert await count(ReviewerNote, ReviewerNote.deleted_at.is_not(None)) == 1

    async def test_a_page_past_the_end_still_reports_the_total(self, api: AsyncClient) -> None:
        """The total rides on the page itself (``count(*) OVER ()``) — except on an
        empty page past the end, which has no row to ride on."""
        cast = await Cast.assemble(api)
        for n in range(3):
            await write_note(api, cast.owner, cast.turn, f"note {n}")

        page_two = await api.get(
            f"/messages/{cast.turn}/notes", params={"page": 2, "page_size": 2}, headers=cast.owner
        )
        past_end = await api.get(
            f"/messages/{cast.turn}/notes", params={"page": 5, "page_size": 2}, headers=cast.owner
        )

        assert [n["body"] for n in page_two.json()["items"]] == ["note 2"]
        assert page_two.json()["meta"]["total_items"] == 3
        assert past_end.json()["items"] == []
        assert past_end.json()["meta"]["total_items"] == 3


# ---------------------------------------------------------------------- tags --
class TestTagsForEveryRole:
    async def test_each_role_tags_with_its_own_vocabulary_and_everyone_sees_every_tag(
        self, api: AsyncClient
    ) -> None:
        cast = await Cast.assemble(api)
        for headers, name in (
            (cast.owner, "Researcher tag"),
            (cast.reviewer, "Reviewer tag"),
            (cast.admin, "Admin tag"),
        ):
            tag_id = await make_tag(api, headers, name)
            response = await api.put(
                f"/messages/{cast.turn}/tags", json={"tag_ids": [tag_id]}, headers=headers
            )
            assert response.status_code == 200, response.text

        for headers in (cast.owner, cast.reviewer, cast.admin):
            items = (
                await api.get(f"/sessions/{cast.session['id']}/messages", headers=headers)
            ).json()["items"]
            assert [(t["name"], t["tagged_by"]["role"]) for t in items[0]["tags"]] == [
                ("Researcher tag", "RESEARCHER"),
                ("Reviewer tag", "REVIEWER"),
                ("Admin tag", "ADMIN"),
            ]
            assert items[1]["tags"] == []

    async def test_get_tags_is_only_the_callers_vocabulary(self, api: AsyncClient) -> None:
        cast = await Cast.assemble(api)
        await make_tag(api, cast.owner, "Owner's")
        await make_tag(api, cast.reviewer, "Reviewer's")

        owner = (await api.get("/tags", headers=cast.owner)).json()
        reviewer = (await api.get("/tags", headers=cast.reviewer)).json()

        assert [t["name"] for t in owner["items"]] == ["Owner's"]
        assert [t["name"] for t in reviewer["items"]] == ["Reviewer's"]

    async def test_a_second_researcher_cannot_tag_a_turn_it_cannot_read(
        self, api: AsyncClient
    ) -> None:
        cast = await Cast.assemble(api)
        tag_id = await make_tag(api, cast.second, "Nosy")

        response = await api.put(
            f"/messages/{cast.turn}/tags", json={"tag_ids": [tag_id]}, headers=cast.second
        )

        assert (response.status_code, response.json()["code"]) == (404, "MESSAGE_NOT_FOUND")
        assert await count(MessageTag) == 0

    async def test_someone_elses_tag_is_refused_and_nothing_changes(self, api: AsyncClient) -> None:
        cast = await Cast.assemble(api)
        mine = await make_tag(api, cast.owner, "Mine")
        theirs = await make_tag(api, cast.reviewer, "Theirs")
        await api.put(f"/messages/{cast.turn}/tags", json={"tag_ids": [mine]}, headers=cast.owner)

        refused = await api.put(
            f"/messages/{cast.turn}/tags", json={"tag_ids": [theirs]}, headers=cast.owner
        )

        assert refused.status_code == 422
        body = refused.json()
        assert body["code"] == "UNKNOWN_TAGS"
        assert [e["field"] for e in body["errors"]] == ["body.tag_ids.0"]
        # The replacement deleted "Mine" before the check refused it; the
        # rollback must have put it back.
        assert await count(MessageTag) == 1

    async def test_names_are_case_insensitive_in_the_database_itself(
        self, api: AsyncClient
    ) -> None:
        cast = await Cast.assemble(api)
        await make_tag(api, cast.owner, "Crisis")

        clash = await api.post("/tags", json={"name": "CRISIS"}, headers=cast.owner)
        elsewhere = await api.post("/tags", json={"name": "CRISIS"}, headers=cast.reviewer)

        assert (clash.status_code, clash.json()["code"]) == (409, "TAG_NAME_TAKEN")
        assert elsewhere.status_code == 201

    async def test_the_database_refuses_a_tag_applied_under_someone_elses_name(
        self, api: AsyncClient
    ) -> None:
        """ADR-045 is a foreign key, not only a rule in TagService."""
        cast = await Cast.assemble(api)
        theirs = await make_tag(api, cast.reviewer, "Reviewer only")
        async with get_sessionmaker()() as db:
            owner_id = (
                await db.execute(text("SELECT id FROM users WHERE role = 'ADMIN' LIMIT 1"))
            ).scalar_one()
            with pytest.raises(IntegrityError) as caught:
                await db.execute(
                    text(
                        "INSERT INTO message_tags (message_id, tag_id, tagged_by) "
                        "VALUES (:m, :t, :u)"
                    ),
                    {"m": cast.turn, "t": theirs, "u": owner_id},
                )
            await db.rollback()

        assert "fk_message_tags_tag_owner" in str(caught.value)


# ----------------------------------------------------------------- transcript --
class TestTheTranscript:
    async def test_each_turn_carries_its_tags_and_live_note_count(self, api: AsyncClient) -> None:
        cast = await Cast.assemble(api)
        first, _, third = (str(t["id"]) for t in cast.turns)
        await write_note(api, cast.reviewer, first)
        doomed = await write_note(api, cast.owner, first)
        await write_note(api, cast.reviewer, third)
        await api.delete(f"/notes/{doomed['id']}", headers=cast.owner)
        tag_id = await make_tag(api, cast.reviewer, "Escalation", "AMBER")
        await api.put(f"/messages/{third}/tags", json={"tag_ids": [tag_id]}, headers=cast.reviewer)

        items = (
            await api.get(f"/sessions/{cast.session['id']}/messages", headers=cast.owner)
        ).json()["items"]

        assert [i["note_count"] for i in items] == [1, 0, 1]
        assert items[2]["tags"][0]["name"] == "Escalation"
        assert items[2]["tags"][0]["color"] == "AMBER"
        assert items[2]["tags"][0]["tagged_by"]["role"] == "REVIEWER"
        assert items[0]["tags"] == items[1]["tags"] == []

    async def test_put_answers_with_exactly_what_the_transcript_then_shows(
        self, api: AsyncClient
    ) -> None:
        cast = await Cast.assemble(api)
        tag_id = await make_tag(api, cast.reviewer, "Escalation")
        answered = (
            await api.put(
                f"/messages/{cast.turn}/tags", json={"tag_ids": [tag_id]}, headers=cast.reviewer
            )
        ).json()

        items = (
            await api.get(f"/sessions/{cast.session['id']}/messages", headers=cast.reviewer)
        ).json()["items"]

        assert answered == {"message_id": cast.turn, "tags": items[0]["tags"]}


# --------------------------------------------------------------- concurrency --
class TestRaces:
    async def test_eight_concurrent_edits_of_one_note_land_exactly_one(
        self, api: AsyncClient
    ) -> None:
        """Run as an actual race, made certain to overlap: the note's row is held
        locked from another connection while all eight requests start, so every
        one of them is in flight before any can finish. The service's own row
        lock then serialises them, and the revision check refuses every edit
        made against the revision the first one replaced. Without that lock all
        eight would read revision 1, and seven would die on the revisions' unique
        index instead of being told to reload."""
        cast = await Cast.assemble(api)
        note = await write_note(api, cast.owner, cast.turn, "original")

        async with get_engine().connect() as holder:
            await holder.execute(
                text("SELECT id FROM reviewer_notes WHERE id = :id FOR UPDATE"), {"id": note["id"]}
            )
            racing = asyncio.gather(
                *(
                    api.patch(
                        f"/notes/{note['id']}",
                        json={"body": f"edit {n}", "revision": 1},
                        headers=cast.owner,
                    )
                    for n in range(8)
                )
            )
            await asyncio.sleep(0.5)
            await holder.rollback()
        responses = await racing

        statuses = sorted(r.status_code for r in responses)
        assert statuses == [200] + [409] * 7, [r.text for r in responses]
        assert {r.json()["code"] for r in responses if r.status_code == 409} == {
            "NOTE_REVISION_CONFLICT"
        }
        assert await count(ReviewerNoteRevision) == 1
        winner = next(r.json() for r in responses if r.status_code == 200)
        thread = (await api.get(f"/messages/{cast.turn}/notes", headers=cast.owner)).json()
        assert thread["items"][0]["body"] == winner["body"]
        assert thread["items"][0]["revision"] == 2

    async def test_eight_concurrent_creations_of_one_tag_name_create_one(
        self, api: AsyncClient
    ) -> None:
        cast = await Cast.assemble(api)

        responses = await asyncio.gather(
            *(
                api.post(
                    "/tags",
                    json={"name": "Escalation" if n % 2 else "ESCALATION"},
                    headers=cast.reviewer,
                )
                for n in range(8)
            )
        )

        assert sorted(r.status_code for r in responses) == [201] + [409] * 7
        assert await count(Tag) == 1

    async def test_concurrent_replacements_by_one_person_end_with_one_requested_set(
        self, api: AsyncClient
    ) -> None:
        """Without the row lock on the turn, two replacements can each delete only
        what the other has not inserted yet, and the turn ends with a mixture
        that nobody asked for."""
        cast = await Cast.assemble(api)
        tags = [await make_tag(api, cast.reviewer, f"T{n}") for n in range(8)]
        requested = [frozenset({tags[n], tags[(n + 1) % 8]}) for n in range(8)]

        responses = await asyncio.gather(
            *(
                api.put(
                    f"/messages/{cast.turn}/tags",
                    json={"tag_ids": sorted(wanted)},
                    headers=cast.reviewer,
                )
                for wanted in requested
            )
        )

        assert all(r.status_code == 200 for r in responses), [r.text for r in responses]
        async with get_sessionmaker()() as db:
            final = frozenset(
                str(row)
                for row in (
                    await db.execute(
                        select(MessageTag.tag_id).where(
                            MessageTag.message_id == uuid.UUID(cast.turn)
                        )
                    )
                ).scalars()
            )
        assert final in requested

    async def test_two_people_tagging_one_turn_at_once_keep_both(self, api: AsyncClient) -> None:
        cast = await Cast.assemble(api)
        owner_tags = [await make_tag(api, cast.owner, f"O{n}") for n in range(4)]
        reviewer_tags = [await make_tag(api, cast.reviewer, f"R{n}") for n in range(4)]

        await asyncio.gather(
            *(
                api.put(f"/messages/{cast.turn}/tags", json={"tag_ids": [tag]}, headers=headers)
                for tag, headers in [(t, cast.owner) for t in owner_tags[:1]]
                + [(t, cast.reviewer) for t in reviewer_tags[:1]]
            )
        )

        items = (
            await api.get(f"/sessions/{cast.session['id']}/messages", headers=cast.admin)
        ).json()["items"]
        assert sorted(t["name"] for t in items[0]["tags"]) == ["O0", "R0"]


# --------------------------------------------------------------------- audit --
class TestTheAuditTrail:
    async def test_no_note_text_and_no_tag_name_is_ever_recorded(self, api: AsyncClient) -> None:
        cast = await Cast.assemble(api)
        note = await write_note(api, cast.reviewer, cast.turn, SECRET)
        await api.patch(
            f"/notes/{note['id']}",
            json={"body": SECRET + " Updated.", "revision": 1},
            headers=cast.reviewer,
        )
        tag_id = await make_tag(api, cast.reviewer, SECRET_TAG)
        await api.put(
            f"/messages/{cast.turn}/tags", json={"tag_ids": [tag_id]}, headers=cast.reviewer
        )
        await api.delete(f"/notes/{note['id']}", headers=cast.reviewer)

        async with get_sessionmaker()() as db:
            entries = (await db.execute(select(AuditLog))).scalars().all()

        actions = {e.action for e in entries}
        assert {"note.create", "note.update", "note.delete", "tag.create", "message.tag"} <= actions
        recorded = " ".join(str(e.changes) for e in entries)
        assert "clinical lead" not in recorded
        assert SECRET_TAG not in recorded

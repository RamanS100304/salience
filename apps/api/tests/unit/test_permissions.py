"""The RBAC capability matrix (§6.3)."""

from __future__ import annotations

import pytest

from app.core.permissions import Permission, Role, has_permission, permissions_for


def test_admin_holds_every_permission() -> None:
    assert permissions_for(Role.ADMIN) == frozenset(Permission)


def test_reviewer_cannot_mutate_conversation_data() -> None:
    for permission in (
        Permission.PERSON_WRITE,
        Permission.SESSION_WRITE,
        Permission.MESSAGE_WRITE,
        Permission.ANALYSIS_RUN,
    ):
        assert not has_permission(Role.REVIEWER, permission)


def test_reviewer_can_annotate_and_report() -> None:
    for permission in (
        Permission.NOTE_WRITE,
        Permission.TAG_WRITE,
        Permission.REPORT_GENERATE,
        Permission.MODEL_READ,
    ):
        assert has_permission(Role.REVIEWER, permission)


def test_researcher_holds_every_annotation_capability_a_reviewer_does() -> None:
    """The two roles differ in kind, not in degree.

    Until M3 this asserted plain set containment, which happened to hold because
    a Researcher could do everything a Reviewer could and more. ADR-025 broke
    that: a Reviewer reads the whole corpus and a Researcher reads only their
    own, so ``REVIEWER <= RESEARCHER`` is now false — and asserting it would
    quietly push every researcher into seeing everyone's subjects the next time
    someone "fixed" the failure by chaining the sets again.

    What must remain true is the part the containment was standing in for: a
    Researcher can do all of a Reviewer's annotation work.
    """
    shared = permissions_for(Role.REVIEWER) - {Permission.PERSON_READ_ALL}
    assert shared <= permissions_for(Role.RESEARCHER)


def test_only_a_researchers_own_subjects_are_in_scope() -> None:
    """The read asymmetry ADR-025 introduces, asserted in both directions."""
    assert has_permission(Role.REVIEWER, Permission.PERSON_READ_ALL)
    assert has_permission(Role.ADMIN, Permission.PERSON_READ_ALL)
    assert not has_permission(Role.RESEARCHER, Permission.PERSON_READ_ALL)


def test_only_an_admin_may_write_data_it_does_not_own() -> None:
    assert has_permission(Role.ADMIN, Permission.PERSON_WRITE_ALL)
    for role in (Role.RESEARCHER, Role.REVIEWER):
        assert not has_permission(role, Permission.PERSON_WRITE_ALL)


def test_only_an_admin_may_see_or_delete_other_peoples_reports() -> None:
    """ADR-072 and ADR-075: a report is its requester's."""
    for permission in (Permission.REPORT_READ_ALL, Permission.REPORT_DELETE_ALL):
        assert has_permission(Role.ADMIN, permission)
        for role in (Role.RESEARCHER, Role.REVIEWER):
            assert not has_permission(role, permission)


def test_only_admin_governs() -> None:
    for role in (Role.RESEARCHER, Role.REVIEWER):
        assert not has_permission(role, Permission.USER_MANAGE)
        assert not has_permission(role, Permission.AUDIT_READ)


@pytest.mark.parametrize("role", list(Role))
def test_every_role_has_a_defined_permission_set(role: Role) -> None:
    assert permissions_for(role)

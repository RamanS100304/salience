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


def test_researcher_extends_reviewer() -> None:
    assert permissions_for(Role.REVIEWER) <= permissions_for(Role.RESEARCHER)


def test_only_admin_governs() -> None:
    for role in (Role.RESEARCHER, Role.REVIEWER):
        assert not has_permission(role, Permission.USER_MANAGE)
        assert not has_permission(role, Permission.AUDIT_READ)


@pytest.mark.parametrize("role", list(Role))
def test_every_role_has_a_defined_permission_set(role: Role) -> None:
    assert permissions_for(role)

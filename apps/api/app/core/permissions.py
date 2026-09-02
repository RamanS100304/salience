"""Roles, permissions, and the capability matrix.

This module is deliberately free of framework imports: it is a pure description
of *what each role may do*. The FastAPI dependency that enforces it lives in
``app.api.deps``, and the row-level ownership check lives in each service.

Both layers are mandatory. A route guard alone answers "may this role call this
endpoint"; it cannot answer "does this row belong to this user". Skipping the
second is the standard way a multi-tenant system leaks data.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final


class Role(StrEnum):
    """A user's assigned role. Stored on ``users.role``."""

    ADMIN = "ADMIN"
    RESEARCHER = "RESEARCHER"
    REVIEWER = "REVIEWER"


class Permission(StrEnum):
    """A single capability. Endpoints and UI gates are expressed in these."""

    # Conversation data
    PERSON_READ_ALL = "person:read_all"
    PERSON_READ_OWN = "person:read_own"
    PERSON_WRITE = "person:write"
    PERSON_DELETE = "person:delete"
    SESSION_WRITE = "session:write"
    MESSAGE_WRITE = "message:write"

    # Analysis
    ANALYSIS_RUN = "analysis:run"
    MODEL_READ = "model:read"

    # Annotation
    NOTE_WRITE = "note:write"
    TAG_WRITE = "tag:write"

    # Outputs
    REPORT_GENERATE = "report:generate"

    # Governance
    USER_MANAGE = "user:manage"
    AUDIT_READ = "audit:read"


_REVIEWER: Final[frozenset[Permission]] = frozenset(
    {
        Permission.PERSON_READ_OWN,
        Permission.NOTE_WRITE,
        Permission.TAG_WRITE,
        Permission.REPORT_GENERATE,
        Permission.MODEL_READ,
    }
)

_RESEARCHER: Final[frozenset[Permission]] = _REVIEWER | {
    Permission.PERSON_WRITE,
    Permission.PERSON_DELETE,
    Permission.SESSION_WRITE,
    Permission.MESSAGE_WRITE,
    Permission.ANALYSIS_RUN,
}

_ADMIN: Final[frozenset[Permission]] = frozenset(Permission)

#: The single source of truth for §6.3 of the architecture document.
ROLE_PERMISSIONS: Final[dict[Role, frozenset[Permission]]] = {
    Role.REVIEWER: _REVIEWER,
    Role.RESEARCHER: _RESEARCHER,
    Role.ADMIN: _ADMIN,
}


def has_permission(role: Role, permission: Permission) -> bool:
    """Return whether ``role`` grants ``permission``."""
    return permission in ROLE_PERMISSIONS[role]


def permissions_for(role: Role) -> frozenset[Permission]:
    """Return every permission granted to ``role``.

    Serialised to the frontend on ``/auth/me`` so ``<RoleGate>`` can hide
    unusable controls without hard-coding the matrix a second time in TypeScript.
    """
    return ROLE_PERMISSIONS[role]

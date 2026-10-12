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
    PERSON_WRITE_ALL = "person:write_all"
    PERSON_DELETE = "person:delete"
    SESSION_WRITE = "session:write"
    MESSAGE_WRITE = "message:write"

    # Analysis
    ANALYSIS_RUN = "analysis:run"
    MODEL_READ = "model:read"

    # Annotation
    NOTE_WRITE = "note:write"
    NOTE_MODERATE = "note:moderate"
    TAG_WRITE = "tag:write"

    # Outputs
    REPORT_GENERATE = "report:generate"
    #: See and download reports other people requested (M7, ADR-072). Admin only:
    #: a report is its requester's, and every other role sees its own.
    REPORT_READ_ALL = "report:read_all"
    #: Delete reports other people requested (M7, ADR-075). Admin only: every
    #: role deletes its own, and only the Admin may delete someone else's.
    REPORT_DELETE_ALL = "report:delete_all"

    # Governance
    USER_MANAGE = "user:manage"
    AUDIT_READ = "audit:read"


#: Capabilities every authenticated role has, whatever else it can do.
_BASELINE: Final[frozenset[Permission]] = frozenset(
    {
        Permission.PERSON_READ_OWN,
        Permission.NOTE_WRITE,
        Permission.TAG_WRITE,
        Permission.REPORT_GENERATE,
        Permission.MODEL_READ,
    }
)

#: A Reviewer reads the whole corpus and writes none of it.
#:
#: The approved RBAC matrix says a Reviewer sees *assigned* subjects, but no
#: assignment table exists anywhere in the ER diagram, and a Reviewer has no
#: PERSON_WRITE so owns nothing. Read the matrix literally and the role sees an
#: empty list and cannot do the annotation work M5 gives it. PERSON_READ_ALL is
#: the narrowest workable reading: it widens what a Reviewer may *see*, never
#: what they may change. Recorded as ADR-025, and the scope is resolved in
#: exactly one place — ``ConversationAccessPolicy`` — so the assignment table
#: planned for M9 narrows it there rather than across every service.
_REVIEWER: Final[frozenset[Permission]] = _BASELINE | {Permission.PERSON_READ_ALL}

#: A Researcher reads and writes only their own subjects. Note that the
#: Reviewer's read grant is deliberately *not* inherited here: these two roles
#: differ in kind, not in degree, and chaining the sets would silently hand
#: every researcher the whole corpus.
_RESEARCHER: Final[frozenset[Permission]] = _BASELINE | {
    Permission.PERSON_WRITE,
    Permission.PERSON_DELETE,
    Permission.SESSION_WRITE,
    Permission.MESSAGE_WRITE,
    Permission.ANALYSIS_RUN,
}

#: An Admin holds every capability, including PERSON_WRITE_ALL — the one that
#: permits modifying a subject someone else owns — and NOTE_MODERATE (M5a), the
#: one that permits editing or deleting a note someone else wrote.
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

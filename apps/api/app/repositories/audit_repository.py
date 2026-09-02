"""Data access for the audit trail.

Write-only by design. The M9 viewer adds reads; nothing in the system updates or
deletes a row here, and no repository method exists to do so.
"""

from __future__ import annotations

from app.models.audit_log import AuditLog
from app.repositories.base import BaseRepository


class AuditRepository(BaseRepository[AuditLog]):
    model = AuditLog

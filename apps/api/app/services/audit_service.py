"""The audit trail writer.

Every security-relevant mutation goes through here. Two rules make the trail
trustworthy:

1. **It never raises.** An audit write must not be able to fail a request that
   otherwise succeeded — but a failure to record must itself be logged loudly,
   because a silently empty audit trail is worse than none at all.
2. **It never records a secret.** No password, token, or message text enters
   ``changes``. The columns are deliberately narrow so that writing one is an
   explicit act.
"""

from __future__ import annotations

import uuid
from typing import Any

from app.core.context import RequestContext
from app.core.logging import get_logger
from app.models.audit_log import AuditLog
from app.repositories.protocols import AuditRepositoryProtocol

logger = get_logger(__name__)

#: Keys that must never reach the audit table, whatever a caller passes.
_FORBIDDEN_KEYS = frozenset(
    {
        "password",
        "new_password",
        "current_password",
        "token",
        "refresh_token",
        "access_token",
        "password_hash",
        "token_hash",
        "secret",
    }
)


class AuditService:
    def __init__(self, repository: AuditRepositoryProtocol) -> None:
        self._repository = repository

    async def record(
        self,
        *,
        action: str,
        context: RequestContext,
        actor_id: uuid.UUID | None = None,
        entity_type: str | None = None,
        entity_id: uuid.UUID | None = None,
        changes: dict[str, Any] | None = None,
    ) -> None:
        """Append one entry. Never raises."""
        payload = {k: v for k, v in (changes or {}).items() if k not in _FORBIDDEN_KEYS}
        if len(payload) != len(changes or {}):
            logger.warning("audit_payload_redacted", action=action)

        try:
            await self._repository.add(
                AuditLog(
                    actor_id=actor_id,
                    action=action,
                    entity_type=entity_type,
                    entity_id=entity_id,
                    ip_address=context.ip_address,
                    user_agent=context.short_user_agent,
                    changes=payload,
                )
            )
        except Exception as exc:
            logger.error("audit_write_failed", action=action, error=str(exc))

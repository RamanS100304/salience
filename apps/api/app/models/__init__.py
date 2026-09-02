"""ORM model registry.

Every model module must be imported here. Alembic's autogenerate walks
``Base.metadata``, and a model that is never imported is a table that silently
never gets a migration.

Modules are added as their owning module lands:
    M1  user, auth_token, user_settings
    M3  person, conversation_session, message
    M4  model_version, prediction
    M5  reviewer_note, tag
    M7  report
    M9  audit_log
"""

from __future__ import annotations

from app.models.base import Base, SoftDeleteMixin, TimestampMixin, UUIDPkMixin

__all__ = ["Base", "SoftDeleteMixin", "TimestampMixin", "UUIDPkMixin"]

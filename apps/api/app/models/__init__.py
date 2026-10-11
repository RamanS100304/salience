"""ORM model registry.

Every model module must be imported here. Alembic's autogenerate walks
``Base.metadata``, and a model that is never imported is a table that silently
never gets a migration.

Modules are added as their owning module lands:
    M1  user, auth_token, user_settings, audit_log
    M3  person, conversation_session, message
    M4  model_version, prediction
    M5a reviewer_note, tag
    M7  report
"""

from __future__ import annotations

from app.models.audit_log import AuditAction, AuditLog
from app.models.auth_token import PasswordResetToken, RefreshToken
from app.models.base import Base, SoftDeleteMixin, TimestampMixin, UUIDPkMixin
from app.models.conversation_session import ConversationSession
from app.models.message import Message
from app.models.model_version import ModelVersion
from app.models.person import Person
from app.models.prediction import Prediction, PredictionToken
from app.models.report import Report
from app.models.reviewer_note import ReviewerNote, ReviewerNoteRevision
from app.models.tag import MessageTag, Tag
from app.models.user import User
from app.models.user_settings import UserSettings

__all__ = [
    "AuditAction",
    "AuditLog",
    "Base",
    "ConversationSession",
    "Message",
    "MessageTag",
    "ModelVersion",
    "PasswordResetToken",
    "Person",
    "Prediction",
    "PredictionToken",
    "RefreshToken",
    "Report",
    "ReviewerNote",
    "ReviewerNoteRevision",
    "SoftDeleteMixin",
    "Tag",
    "TimestampMixin",
    "UUIDPkMixin",
    "User",
    "UserSettings",
]

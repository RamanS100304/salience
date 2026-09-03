"""Wire schemas shared by every endpoint.

These are the response shapes the frontend is generated against, so they are
part of the public contract and change only through a versioned migration.
"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.ai.labels import EMOTIONS, RISK_LEVELS, TOKEN_TYPES, Emotion, RiskLevel, TokenType
from app.core.constants import APP_VERSION
from app.core.pagination import CursorMeta, CursorPage, Page, PageMeta

__all__ = [
    "CursorMeta",
    "CursorPage",
    "ErrorDetail",
    "HealthResponse",
    "IdResponse",
    "Page",
    "PageMeta",
    "ProblemDetail",
    "ReadinessCheck",
    "ReadinessResponse",
    "VocabularyResponse",
]


class ErrorDetail(BaseModel):
    """One field-level validation failure inside a ProblemDetail."""

    field: str = Field(description="Dotted path to the offending field, e.g. 'body.email'")
    message: str
    type: str | None = Field(default=None, description="Machine-readable validation rule name")


class ProblemDetail(BaseModel):
    """RFC 9457 Problem Details — the only error shape this API returns."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "type": "https://api.salience.app/errors/resource-not-found",
                "title": "Resource not found",
                "status": 404,
                "detail": "Session 018f… does not exist or you do not have access to it",
                "code": "SESSION_NOT_FOUND",
                "request_id": "01J8ZR8Q5S0000000000000000",
                "errors": [],
            }
        }
    )

    type: str = Field(description="Stable URI identifying the problem class")
    title: str = Field(description="Short, human-readable summary; does not vary per occurrence")
    status: int = Field(description="HTTP status code")
    detail: str = Field(description="Explanation specific to this occurrence")
    code: str = Field(description="Machine-readable error code for client branching")
    request_id: str | None = Field(
        default=None, description="Correlates with the X-Request-ID header"
    )
    errors: list[ErrorDetail] = Field(default_factory=list)


class IdResponse(BaseModel):
    """Returned by creation endpoints that do not echo the full entity."""

    id: UUID


class HealthResponse(BaseModel):
    """Liveness. Answers "is this process running", nothing more."""

    status: Literal["ok"] = "ok"
    service: str = "salience-api"
    version: str = APP_VERSION
    environment: str


class ReadinessCheck(BaseModel):
    """Result of one dependency probe."""

    name: str
    status: Literal["ok", "degraded", "failed"]
    detail: str | None = None
    duration_ms: float


class ReadinessResponse(BaseModel):
    """Readiness. Answers "can this process actually serve traffic"."""

    status: Literal["ok", "degraded", "failed"]
    version: str = APP_VERSION
    environment: str
    checks: list[ReadinessCheck]


class VocabularyResponse(BaseModel):
    """The frozen prediction vocabularies (ADR-015).

    Exposed as an endpoint from M0 — before any model exists — so the generated
    TypeScript contract carries the emotion union from the very first commit and
    the design system can key its palette to it exhaustively.
    """

    risk_levels: list[RiskLevel] = Field(default_factory=lambda: list(RISK_LEVELS))
    emotions: list[Emotion] = Field(default_factory=lambda: list(EMOTIONS))
    token_types: list[TokenType] = Field(default_factory=lambda: list(TOKEN_TYPES))
    risk_scores: dict[str, int] = Field(
        description="Ordinal encoding used by the analytics engine",
    )
    emotion_valence: dict[str, str] = Field(
        description="negative | neutral | positive, per emotion",
    )
    disclaimer: str = Field(description="Required decision-support notice")

    @staticmethod
    def json_schema_extra() -> dict[str, Any]:  # pragma: no cover - documentation helper
        return {}

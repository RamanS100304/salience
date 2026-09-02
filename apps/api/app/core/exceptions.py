"""The domain error hierarchy.

Services raise these. They never raise ``HTTPException`` — a service that knows
about HTTP status codes cannot be reused by a worker, a CLI, or a test without
dragging FastAPI along with it (ADR-004, rule 2).

``app.api.errors`` is the single place that translates these into RFC 9457
Problem Details responses. As a consequence, no router in this codebase contains
a ``try/except``.
"""

from __future__ import annotations

from typing import Any


class DomainError(Exception):
    """Base class for every expected, attributable failure in the domain."""

    status_code: int = 500
    code: str = "INTERNAL_ERROR"
    title: str = "Internal server error"

    def __init__(
        self,
        detail: str | None = None,
        *,
        code: str | None = None,
        title: str | None = None,
        status_code: int | None = None,
        errors: list[dict[str, Any]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.detail = detail or self.title
        self.code = code or self.code
        self.title = title or self.title
        self.status_code = status_code or self.status_code
        self.errors = errors or []
        self.headers = headers or {}
        super().__init__(self.detail)

    def __repr__(self) -> str:  # pragma: no cover - debugging affordance
        return f"{type(self).__name__}(code={self.code!r}, detail={self.detail!r})"


# --------------------------------------------------------------------- 4xx ---
class NotFoundError(DomainError):
    status_code = 404
    code = "RESOURCE_NOT_FOUND"
    title = "Resource not found"

    @classmethod
    def for_entity(cls, entity: str, identifier: Any) -> NotFoundError:
        """Deliberately ambiguous between "absent" and "not yours".

        Distinguishing the two turns a 404 into an existence oracle, which is how
        a pseudonymous dataset leaks its size and identifiers.
        """
        return cls(
            f"{entity} {identifier} does not exist or you do not have access to it",
            code=f"{entity.upper().replace(' ', '_')}_NOT_FOUND",
        )


class ValidationFailedError(DomainError):
    status_code = 422
    code = "VALIDATION_FAILED"
    title = "Validation failed"


class ConflictError(DomainError):
    status_code = 409
    code = "RESOURCE_CONFLICT"
    title = "Conflicting state"


class AuthenticationError(DomainError):
    status_code = 401
    code = "NOT_AUTHENTICATED"
    title = "Authentication required"

    def __init__(self, detail: str | None = None, **kwargs: Any) -> None:
        kwargs.setdefault("headers", {"WWW-Authenticate": "Bearer"})
        super().__init__(detail, **kwargs)


class TokenExpiredError(AuthenticationError):
    code = "TOKEN_EXPIRED"
    title = "Access token expired"


class AuthorizationError(DomainError):
    status_code = 403
    code = "PERMISSION_DENIED"
    title = "Insufficient permissions"


class RateLimitedError(DomainError):
    status_code = 429
    code = "RATE_LIMITED"
    title = "Too many requests"


# --------------------------------------------------------------------- 5xx ---
class ExternalServiceError(DomainError):
    status_code = 502
    code = "EXTERNAL_SERVICE_ERROR"
    title = "Upstream service failed"


class AIProviderError(ExternalServiceError):
    """Raised when a distress, emotion, or explainability provider fails.

    The prediction row is already persisted as FAILED with the message stored
    before this propagates, so the failure is auditable rather than merely logged.
    """

    code = "AI_PROVIDER_ERROR"
    title = "Analysis provider failed"


class StorageError(DomainError):
    status_code = 500
    code = "STORAGE_ERROR"
    title = "Storage operation failed"


class ServiceUnavailableError(DomainError):
    status_code = 503
    code = "SERVICE_UNAVAILABLE"
    title = "Service temporarily unavailable"


class DatabaseUnavailableError(ServiceUnavailableError):
    code = "DATABASE_UNAVAILABLE"
    title = "Database unreachable"

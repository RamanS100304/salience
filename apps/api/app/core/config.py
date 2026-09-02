"""Typed, fail-fast application settings.

Every value the application needs is declared here exactly once. If a required
variable is missing or malformed the process refuses to start — a service that
boots into a half-configured state is far more expensive to debug than one that
never boots at all.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import Field, computed_field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

API_ROOT = Path(__file__).resolve().parents[2]

Environment = Literal["local", "preview", "production"]
AiProvider = Literal["mock", "mentalbert"]
StorageBackendName = Literal["local", "s3"]

#: Shortest secret that makes a HS256 signature worth trusting.
MIN_SECRET_LENGTH = 32

_PLACEHOLDER_SECRETS = frozenset(
    {
        "replace-me-with-a-generated-secret",
        "change-me-generate-a-64-char-random-string",
    }
)


class Settings(BaseSettings):
    """Runtime configuration, loaded from ``apps/api/.env`` and the environment."""

    model_config = SettingsConfigDict(
        env_file=(API_ROOT / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ---------------------------------------------------------------- runtime
    ENVIRONMENT: Environment = "local"
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    API_HOST: str = "127.0.0.1"
    API_PORT: int = 8000

    # --------------------------------------------------------------- database
    # ADR-014: two URLs, two drivers. The runtime uses the pooled endpoint over
    # asyncpg; Alembic uses the direct endpoint over psycopg because PgBouncer's
    # transaction pooling mishandles DDL.
    DATABASE_URL: str
    DIRECT_DATABASE_URL: str

    DB_POOL_SIZE: int = 5
    DB_MAX_OVERFLOW: int = 5
    DB_POOL_RECYCLE_SECONDS: int = 300
    DB_ECHO: bool = False

    REDIS_URL: str | None = None

    # ------------------------------------------------------------------- auth
    JWT_SECRET_KEY: str = "replace-me-with-a-generated-secret"  # noqa: S105 - placeholder
    JWT_ALGORITHM: Literal["HS256", "HS512"] = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=15, ge=1, le=120)
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=7, ge=1, le=90)
    REFRESH_TOKEN_REMEMBER_ME_DAYS: int = Field(default=30, ge=1, le=365)

    # --------------------------------------------------------------------- ai
    AI_PROVIDER: AiProvider = "mock"
    AI_MOCK_LATENCY_MS: int = Field(default=350, ge=0, le=10_000)
    AI_MOCK_FAILURE_RATE: float = Field(default=0.0, ge=0.0, le=1.0)

    # ---------------------------------------------------------------- storage
    STORAGE_BACKEND: StorageBackendName = "local"
    STORAGE_LOCAL_PATH: str = "var/storage"
    STORAGE_S3_BUCKET: str | None = None
    STORAGE_S3_ENDPOINT_URL: str | None = None
    STORAGE_S3_ACCESS_KEY_ID: str | None = None
    STORAGE_S3_SECRET_ACCESS_KEY: str | None = None
    STORAGE_S3_REGION: str = "auto"

    # ------------------------------------------------------------------- http
    # NoDecode disables pydantic-settings' JSON pre-parsing for this field so the
    # validator below can accept the plain comma-separated form that every
    # deployment platform actually uses in its environment editor.
    CORS_ORIGINS: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:3000"],
        description="Origins permitted to call the API; comma-separated in the environment.",
    )

    # ------------------------------------------------------------------- mail
    SMTP_HOST: str | None = None
    SMTP_PORT: int = 587
    SMTP_USER: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_FROM: str = "PulseAI <no-reply@pulseai.local>"

    # ------------------------------------------------------------- validators
    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def _split_origins(cls, value: Any) -> Any:
        """Accept either a comma-separated string or a real list."""
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("DATABASE_URL")
    @classmethod
    def _require_async_driver(cls, value: str) -> str:
        if not value.startswith("postgresql+asyncpg://"):
            raise ValueError(
                "DATABASE_URL must use the async driver, e.g. "
                "postgresql+asyncpg://user:password@host/db — the FastAPI runtime "
                "is fully async and a sync driver will deadlock the event loop."
            )
        return value

    @field_validator("DIRECT_DATABASE_URL")
    @classmethod
    def _require_sync_driver(cls, value: str) -> str:
        if not value.startswith("postgresql+psycopg://"):
            raise ValueError(
                "DIRECT_DATABASE_URL must use the sync psycopg driver, e.g. "
                "postgresql+psycopg://user:password@host/db — Alembic runs DDL "
                "synchronously against the direct (non-pooled) endpoint."
            )
        return value

    @field_validator("STORAGE_LOCAL_PATH")
    @classmethod
    def _normalise_storage_path(cls, value: str) -> str:
        return value.replace("\\", "/").rstrip("/")

    @model_validator(mode="after")
    def _enforce_production_invariants(self) -> Settings:
        if self.ENVIRONMENT == "production":
            if (
                self.JWT_SECRET_KEY in _PLACEHOLDER_SECRETS
                or len(self.JWT_SECRET_KEY) < MIN_SECRET_LENGTH
            ):
                raise ValueError(
                    "JWT_SECRET_KEY must be a generated secret of at least 32 characters "
                    "in production. Generate one with: "
                    'python -c "import secrets; print(secrets.token_urlsafe(48))"'
                )
            if any(origin.startswith("http://") for origin in self.CORS_ORIGINS):
                raise ValueError("CORS_ORIGINS must be HTTPS-only in production.")

        if self.STORAGE_BACKEND == "s3" and not self.STORAGE_S3_BUCKET:
            raise ValueError("STORAGE_S3_BUCKET is required when STORAGE_BACKEND=s3.")

        return self

    # -------------------------------------------------------------- computed
    @computed_field  # type: ignore[prop-decorator]
    @property
    def is_local(self) -> bool:
        return self.ENVIRONMENT == "local"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT == "production"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def docs_url(self) -> str | None:
        """Interactive docs are a development affordance, not a public endpoint."""
        return None if self.is_production else "/docs"

    @computed_field  # type: ignore[prop-decorator]
    @property
    def openapi_url(self) -> str | None:
        return None if self.is_production else "/openapi.json"

    @property
    def storage_local_root(self) -> Path:
        path = Path(self.STORAGE_LOCAL_PATH)
        return path if path.is_absolute() else API_ROOT / path

    @property
    def engine_connect_args(self) -> dict[str, Any]:
        """asyncpg connect arguments for a pooled, TLS-only Neon endpoint.

        Disabling the statement caches is not optional: PgBouncer in transaction
        mode reuses server connections between transactions, which invalidates
        asyncpg's implicit prepared statements. The resulting failures are
        intermittent rather than immediate, which makes them expensive to
        diagnose later — so the setting is pinned here (ADR-014, rule 2).
        """
        return {
            "statement_cache_size": 0,
            "prepared_statement_cache_size": 0,
            "ssl": "require",
            "server_settings": {"application_name": f"pulseai-api/{self.ENVIRONMENT}"},
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings singleton.

    Cached so that importing configuration is free anywhere in the codebase, and
    so that a misconfiguration surfaces exactly once, at startup.
    """
    return Settings()

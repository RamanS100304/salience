"""Typed, fail-fast application settings.

Every value the application needs is declared here exactly once. If a required
variable is missing or malformed the process refuses to start — a service that
boots into a half-configured state is far more expensive to debug than one that
never boots at all.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Final, Literal

from pydantic import Field, computed_field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

API_ROOT = Path(__file__).resolve().parents[2]

#: Hosts for which TLS is neither available nor meaningful. A connection that
#: never leaves the machine cannot be intercepted on the wire, and requiring TLS
#: against one only means a local PostgreSQL — a CI service container, or a
#: developer who prefers one — can never connect at all.
LOOPBACK_HOSTS: Final[frozenset[str]] = frozenset({"localhost", "127.0.0.1", "::1", "[::1]"})


def database_host(url: str) -> str:
    """Extract the host from a SQLAlchemy database URL, without credentials."""
    authority = url.split("://", 1)[-1]
    authority = authority.split("@")[-1]
    authority = authority.split("/", 1)[0]
    host = authority.rsplit(":", 1)[0] if authority.count(":") == 1 else authority
    return host.strip()


def is_loopback(url: str) -> bool:
    """Whether the URL points at the local machine."""
    return database_host(url) in LOOPBACK_HOSTS


Environment = Literal["local", "preview", "production"]

#: What an ``AI_PROVIDER`` value must look like. Deliberately a *shape*, not a
#: list: which providers exist is decided by ``app/ai/registry.py``, and the
#: application refuses to start if the configured one is not registered there.
#: Enumerating them here as well would mean adding a provider touched a file
#: outside ``app/ai/`` — the one thing the swap seam must never require (M4).
AI_PROVIDER_PATTERN: Final[str] = r"^[a-z][a-z0-9_-]{0,31}$"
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
    #: A pooled connection idle for longer than this is probed before use
    #: (``core/db_events.py``, ADR-042). Well under Neon's five-minute
    #: auto-suspend: a connection used more recently than that cannot have been
    #: dropped by it. 0 probes on every checkout, as ``pool_pre_ping`` did.
    DB_PING_IDLE_SECONDS: float = Field(default=30.0, ge=0.0, le=3600.0)
    #: How long opening a connection, and then any one statement, may take
    #: before the driver gives up (ADR-083). Without them an unreachable
    #: database held every request for minutes. A new connection to Neon takes
    #: about 2 s, and the web app gives up on a request after 15 s.
    DB_CONNECT_TIMEOUT_SECONDS: float = Field(default=8.0, gt=0.0, le=60.0)
    DB_STATEMENT_TIMEOUT_SECONDS: float = Field(default=12.0, gt=0.0, le=300.0)

    REDIS_URL: str | None = None

    # ------------------------------------------------------------------- auth
    JWT_SECRET_KEY: str = "replace-me-with-a-generated-secret"  # noqa: S105 - placeholder
    JWT_ALGORITHM: Literal["HS256", "HS512"] = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(default=15, ge=1, le=120)
    REFRESH_TOKEN_EXPIRE_DAYS: int = Field(default=7, ge=1, le=90)
    REFRESH_TOKEN_REMEMBER_ME_DAYS: int = Field(default=30, ge=1, le=365)
    PASSWORD_RESET_TOKEN_EXPIRE_MINUTES: int = Field(default=30, ge=5, le=1440)

    # Account lockout. Throttling by account rather than by IP alone, because
    # an attacker with a botnet has many IPs and only one target email.
    LOGIN_MAX_FAILED_ATTEMPTS: int = Field(default=5, ge=3, le=20)
    LOGIN_LOCKOUT_MINUTES: int = Field(default=15, ge=1, le=1440)

    # --------------------------------------------------------------------- ai
    AI_PROVIDER: str = Field(default="mock", pattern=AI_PROVIDER_PATTERN)
    AI_MOCK_LATENCY_MS: int = Field(default=350, ge=0, le=10_000)
    AI_MOCK_FAILURE_RATE: float = Field(default=0.0, ge=0.0, le=1.0)
    #: How long one ``POST /sessions/{id}:analyze`` may spend starting turns.
    #: A turn starts only while the turns so far suggest it will finish inside
    #: this budget, so a batch stays inside the web app's 15-second timeout
    #: whatever the database's distance or the model's speed (ADR-043).
    ANALYSIS_BATCH_BUDGET_MS: int = Field(default=8_000, ge=500, le=60_000)

    # -------------------------------------------------------------- analytics
    #: The longest date range one analytics request may cover, in days. Every
    #: chart's buckets come from ``generate_series`` over the range, so this is
    #: what bounds the work a single request can ask for (ADR-055). Two years
    #: of days is 731 points, which a chart still draws legibly.
    ANALYTICS_MAX_RANGE_DAYS: int = Field(default=731, ge=7, le=3_660)

    # ---------------------------------------------------------------- reports
    #: Reports rendered at once in this process. Each holds a Chromium page,
    #: about 60 to 100 MB, so the bound is memory as much as CPU (ADR-067).
    REPORT_MAX_CONCURRENT: int = Field(default=2, ge=1, le=8)
    #: How long one report may take, from claiming it to storing the PDF. Past
    #: this it is FAILED with ``REPORT_TIMEOUT`` and its partial work discarded.
    REPORT_TIMEOUT_SECONDS: int = Field(default=90, ge=10, le=600)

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
    # Delivery seam (same pattern as AI and storage): "console" writes the
    # message to the log, which is the correct default for a machine with no
    # mail server. Switching to "smtp" is a config change, not a code change.
    MAILER: Literal["console", "smtp"] = "console"

    #: Base URL used to build links inside outbound mail (password resets).
    APP_PUBLIC_URL: str = "http://localhost:3000"

    SMTP_HOST: str | None = None
    SMTP_PORT: int = 587
    SMTP_USER: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_FROM: str = "Salience <no-reply@salience.example.com>"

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

        if self.MAILER == "smtp" and not self.SMTP_HOST:
            raise ValueError("SMTP_HOST is required when MAILER=smtp.")

        if self.is_production and self.MAILER == "console":
            raise ValueError(
                "MAILER=console discards password-reset emails. Configure SMTP before "
                "deploying to production."
            )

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
    def database_requires_tls(self) -> bool:
        """TLS is mandatory for every database except one on this machine."""
        return not is_loopback(self.DATABASE_URL)

    @property
    def engine_connect_args(self) -> dict[str, Any]:
        """asyncpg connect arguments.

        Disabling the statement caches is not optional: PgBouncer in transaction
        mode reuses server connections between transactions, which invalidates
        asyncpg's implicit prepared statements. The resulting failures are
        intermittent rather than immediate, which makes them expensive to
        diagnose later — so the setting is pinned here (ADR-014, rule 2).

        TLS is required for every remote host and skipped for loopback, where it
        protects nothing and would make a local PostgreSQL — the CI integration
        database, for one — impossible to reach.

        ``timeout`` and ``command_timeout`` are the driver's own limits, kept
        on the client: nothing is sent to the server as a setting, which
        Neon's pooler could refuse (ADR-083).
        """
        args: dict[str, Any] = {
            "statement_cache_size": 0,
            "prepared_statement_cache_size": 0,
            "timeout": self.DB_CONNECT_TIMEOUT_SECONDS,
            "command_timeout": self.DB_STATEMENT_TIMEOUT_SECONDS,
            "server_settings": {"application_name": f"salience-api/{self.ENVIRONMENT}"},
        }
        if self.database_requires_tls:
            args["ssl"] = "require"
        return args


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings singleton.

    Cached so that importing configuration is free anywhere in the codebase, and
    so that a misconfiguration surfaces exactly once, at startup.
    """
    return Settings()

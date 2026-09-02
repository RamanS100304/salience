"""Mailer provider registry.

The same shape as ``app/ai/registry.py``: a name to factory map, selected by
configuration. Adding a provider — SES, Postmark, Resend — is one entry here and
one class, with no change anywhere upstream.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import lru_cache
from typing import Final

from app.core.config import Settings, get_settings
from app.mail.console import ConsoleMailer
from app.mail.contracts import Mailer
from app.mail.smtp import SmtpMailer

_PROVIDERS: Final[dict[str, Callable[[Settings], Mailer]]] = {
    "console": lambda _settings: ConsoleMailer(),
    "smtp": SmtpMailer,
}


@lru_cache(maxsize=1)
def get_mailer() -> Mailer:
    """Return the configured mailer, built once per process."""
    settings = get_settings()
    factory = _PROVIDERS.get(settings.MAILER)
    if factory is None:  # pragma: no cover - unreachable while MAILER is a Literal
        raise ValueError(f"Unknown mailer provider: {settings.MAILER}")
    return factory(settings)

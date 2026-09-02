"""Request context passed into the service layer.

Services need the caller's IP and user agent to write a useful audit entry, but
must not import ``fastapi.Request`` to get them (ADR-004, rule 2). This tiny
value object carries exactly what the domain needs and nothing else, so the same
service is callable from a worker, a CLI, or a test with no HTTP anywhere.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RequestContext:
    """Who and where a request came from, as far as the domain cares."""

    ip_address: str | None = None
    user_agent: str | None = None

    @property
    def short_user_agent(self) -> str | None:
        """Truncated for storage; the full string is unbounded and attacker-supplied."""
        if self.user_agent is None:
            return None
        return self.user_agent[:512]


#: Used by callers with no HTTP context — the seed script, tests, future workers.
SYSTEM_CONTEXT = RequestContext()

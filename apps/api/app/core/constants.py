"""Application-wide constants.

Anything that is a fixed fact about the product rather than a configurable
value belongs here. Configurable values belong in ``app.core.config``.
"""

from __future__ import annotations

from typing import Final

APP_NAME: Final[str] = "Salience"
APP_DESCRIPTION: Final[str] = (
    "Explainable AI Mental Health Conversation Analytics Platform. "
    "A decision-support system: it analyses conversational text and explains its "
    "reasoning. It does not diagnose, and it does not replace a clinician."
)
APP_VERSION: Final[str] = "0.1.0"

API_V1_PREFIX: Final[str] = "/api/v1"

#: Emitted on every response and threaded through every log line.
REQUEST_ID_HEADER: Final[str] = "X-Request-ID"

#: Base URI for RFC 9457 ``type`` values. Never dereferenced at runtime.
PROBLEM_TYPE_BASE: Final[str] = "https://api.salience.app/errors"

#: The one sentence that must appear on every analysis surface and export.
DECISION_SUPPORT_DISCLAIMER: Final[str] = (
    "Salience is a decision-support and research tool. Its output is not a "
    "diagnosis and must not be used as a substitute for professional clinical "
    "judgement."
)

DEFAULT_PAGE_SIZE: Final[int] = 25
MAX_PAGE_SIZE: Final[int] = 100
DEFAULT_CURSOR_LIMIT: Final[int] = 50
MAX_CURSOR_LIMIT: Final[int] = 200

#: How many conversations the dashboard's "recent" and "high-risk" lists hold.
ANALYTICS_SESSION_LIST_LIMIT: Final[int] = 5

#: The trailing window of the trend's moving average, in buckets (§9: a
#: 7-point moving average).
ANALYTICS_MOVING_AVERAGE_POINTS: Final[int] = 7

#: Characters of a turn quoted beside its highest or lowest risk.
ANALYTICS_EXCERPT_CHARS: Final[int] = 160
#: People on the dashboard's "needs attention" list, the most recent first. More
#: than a screenful stops being a list someone works through.
ANALYTICS_ATTENTION_LIMIT: Final[int] = 8
#: Flagged turns listed for one subject or one conversation, the newest first.
ANALYTICS_FLAGGED_LIMIT: Final[int] = 50

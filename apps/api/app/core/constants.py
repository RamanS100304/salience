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

# --------------------------------------------------------------------- M8 ---
#: The longest search text accepted. A search box, not a document.
SEARCH_QUERY_MAX_CHARS: Final[int] = 200
#: Below this many characters a search matches whole words only: a trigram
#: index cannot serve a one- or two-character fragment, and such a fragment
#: matches nearly everything anyway (ADR-076).
SEARCH_PARTIAL_MIN_CHARS: Final[int] = 3
#: Results in each group of the command palette.
SEARCH_QUICK_LIMIT: Final[int] = 5
#: Characters of a message shown around its first match.
SEARCH_SNIPPET_CHARS: Final[int] = 220
#: What ``ts_headline`` puts around each matched word: private-use code points
#: no keyboard types, stripped from the text before it is marked, so a mark is
#: always the database's (``services/search_snippet``).
SEARCH_MATCH_OPEN: Final[str] = "\ue000"
SEARCH_MATCH_CLOSE: Final[str] = "\ue001"
#: Values one facet may name at once (risk levels, emotions, authors, tags).
SEARCH_FACET_MAX_VALUES: Final[int] = 20

# --------------------------------------------------------------------- M7 ---
#: Reports a user may have waiting or being made at once. A further request is
#: refused with 429 ``REPORT_QUEUE_FULL`` until one finishes (ADR-072).
REPORT_MAX_ACTIVE_PER_USER: Final[int] = 3
#: Conversations in a person report that get their own summary, the most recent
#: first. Each is one statement (``AnalyticsService.session``); past this many,
#: the rest are listed with their figures and without a summary (ADR-068).
REPORT_PERSON_SUMMARY_LIMIT: Final[int] = 40
#: Messages shown either side of a high-risk message in a person report.
REPORT_CONTEXT_MESSAGES: Final[int] = 1
#: How a report is offered for download.
REPORT_CONTENT_TYPE: Final[str] = "application/pdf"
#: Attempts before an interrupted report is given up as FAILED.
REPORT_MAX_ATTEMPTS: Final[int] = 2

# --- Audit viewer (ADR-082) ----------------------------------------------
#: The one action a visitor with no account can cause: a sign-in attempt with
#: an address that has no account. Every other entry with no actor is
#: Salience's own (a withdrawn report's file removed).
AUDIT_ANONYMOUS_ACTION: Final[str] = "auth.login_failed"

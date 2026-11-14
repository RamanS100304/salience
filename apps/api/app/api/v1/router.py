"""The v1 API surface.

Every endpoint router is mounted here and nowhere else, so this file is an
accurate table of contents for the API. Later modules append to it; they never
reorganise it.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.endpoints import (
    analytics,
    audit_logs,
    auth,
    conversation_sessions,
    health,
    messages,
    meta,
    models_info,
    notes,
    persons,
    predictions,
    reports,
    search,
    tags,
    users,
)

api_router = APIRouter()

# M0 — Foundation
api_router.include_router(health.router)
api_router.include_router(meta.router)

# M1 — Authentication & RBAC
api_router.include_router(auth.router)
api_router.include_router(users.router)

# M3 — Conversation Manager
#
# Two routers share the /sessions prefix. Starlette matches routes in
# registration order, so the more specific transcript paths are mounted first
# and the precedence is stated here rather than left to depend on the order
# the modules happen to be imported in.
api_router.include_router(persons.router)
api_router.include_router(messages.transcript_router)
api_router.include_router(conversation_sessions.router)
api_router.include_router(messages.router)

# M4 — AI service layer
#
# ``…:analyze`` paths share their prefixes with the M3 routers above. A POST to
# ``/sessions/{id}:analyze`` only partially matches the M3 ``/{session_id}``
# routes (wrong method), so Starlette keeps looking and the precedence below is
# not load-bearing — but it is stated rather than left to chance.
api_router.include_router(predictions.session_router)
api_router.include_router(predictions.message_router)
api_router.include_router(models_info.router)

# M5a — Annotation
#
# ``/messages/{id}/notes`` and ``/messages/{id}/tags`` share the M3 prefix but
# are one segment deeper than ``/messages/{message_id}``, so no M3 route can
# match them; ``/notes`` and ``/tags`` are new prefixes.
api_router.include_router(notes.message_router)
api_router.include_router(notes.router)
api_router.include_router(tags.router)
api_router.include_router(tags.message_router)

# M6 — Analytics
#
# A new prefix; nothing above can match it.
api_router.include_router(analytics.router)

# M7 — Reports
#
# A new prefix; nothing above can match it.
api_router.include_router(reports.router)

# M8 — Search
#
# A new prefix; nothing above can match it.
api_router.include_router(search.router)

# Audit log viewer (ADR-082)
#
# A new prefix; nothing above can match it. (The model information page is
# M9's, on M4's /models.)
api_router.include_router(audit_logs.router)

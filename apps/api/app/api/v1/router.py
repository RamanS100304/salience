"""The v1 API surface.

Every endpoint router is mounted here and nowhere else, so this file is an
accurate table of contents for the API. Later modules append to it; they never
reorganise it.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.endpoints import (
    auth,
    conversation_sessions,
    health,
    messages,
    meta,
    persons,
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
# M4  predictions
# M5  notes, tags
# M6  analytics
# M7  reports
# M8  search
# M9  settings, models_info, audit

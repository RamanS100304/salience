"""The v1 API surface.

Every endpoint router is mounted here and nowhere else, so this file is an
accurate table of contents for the API. Later modules append to it; they never
reorganise it.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1.endpoints import auth, health, meta, users

api_router = APIRouter()

# M0 — Foundation
api_router.include_router(health.router)
api_router.include_router(meta.router)

# M1 — Authentication & RBAC
api_router.include_router(auth.router)
api_router.include_router(users.router)
# M3  persons, conversation_sessions, messages
# M4  predictions
# M5  notes, tags
# M6  analytics
# M7  reports
# M8  search
# M9  settings, models_info, audit

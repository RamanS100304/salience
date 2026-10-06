"""Model information — what ``AI_PROVIDER`` is serving right now.

M4 publishes the running pipeline so the analysis workspace can tell a
prediction made by the current models from one made by earlier ones. M9's Model
Information page builds on the same route.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import AnalysisServiceDep, require_permission
from app.core.permissions import Permission
from app.models.user import User
from app.schemas.analysis import ActiveModels

router = APIRouter(prefix="/models", tags=["analysis"])

RequireModelRead = Annotated[User, Depends(require_permission(Permission.MODEL_READ))]


@router.get(
    "",
    response_model=ActiveModels,
    summary="Active models",
    description=(
        "The three components the running configuration analyses with, by "
        "provider, name and version. Compare a prediction's `models` against "
        "these to tell whether it was made by the models running now."
    ),
)
async def active_models(service: AnalysisServiceDep, _actor: RequireModelRead) -> ActiveModels:
    return await service.active_models()

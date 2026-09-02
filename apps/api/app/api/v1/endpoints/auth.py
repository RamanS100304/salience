"""Authentication endpoints.

Thin by design: validate, delegate, serialise. No business rule and no
``try/except`` appears here — every failure is a domain error raised by the
service and rendered by ``app/api/errors.py``.

Note the status codes. ``/forgot-password`` answers 202 whether or not the
address exists, because a 404 there would turn the endpoint into an
account-existence oracle. ``/logout`` answers 204 even for an unknown token,
because signing out something already dead is the desired end state, not a
failure.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Body, status

from app.api.deps import AccessClaimsDep, AuthServiceDep, CurrentUserDep, RequestCtx
from app.schemas.auth import (
    AcceptedResponse,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    LoginResponse,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    ResetPasswordRequest,
    SessionSummary,
    TokenPair,
)
from app.schemas.user import CurrentUser, UserPublic
from app.services.user_service import UserService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=UserPublic,
    status_code=status.HTTP_201_CREATED,
    summary="Create an account",
    description=(
        "Creates a Researcher account. The role is never taken from the request "
        "body — an endpoint that accepts a role is a privilege-escalation endpoint."
    ),
)
async def register(
    data: RegisterRequest, service: AuthServiceDep, context: RequestCtx
) -> UserPublic:
    user = await service.register(data, context)
    return UserPublic.model_validate(user)


@router.post(
    "/login",
    response_model=LoginResponse,
    summary="Exchange credentials for a token pair",
    description=(
        "Answers identically for an unknown address and a wrong password, and "
        "spends the same amount of CPU on both, so neither the body nor the "
        "response time reveals whether an account exists."
    ),
)
async def login(data: LoginRequest, service: AuthServiceDep, context: RequestCtx) -> LoginResponse:
    user, tokens = await service.login(data, context)
    return LoginResponse(
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        expires_in=tokens.expires_in,
        user=UserPublic.model_validate(user),
    )


@router.post(
    "/refresh",
    response_model=TokenPair,
    summary="Rotate a refresh token",
    description=(
        "Revokes the presented token and issues a successor in the same family. "
        "Presenting an already-revoked token is treated as reuse: the entire "
        "family is revoked and the response is 401."
    ),
)
async def refresh(data: RefreshRequest, service: AuthServiceDep, context: RequestCtx) -> TokenPair:
    return await service.refresh(data.refresh_token, context)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="End the current session, or all of them",
)
async def logout(
    data: Annotated[LogoutRequest, Body()],
    service: AuthServiceDep,
    context: RequestCtx,
    user: CurrentUserDep,
) -> None:
    await service.logout(
        presented_token=data.refresh_token,
        all_sessions=data.all_sessions,
        user_id=user.id,
        context=context,
    )


@router.post(
    "/forgot-password",
    response_model=AcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Request a password reset link",
    description="Always answers 202, whether or not the address is registered.",
)
async def forgot_password(
    data: ForgotPasswordRequest, service: AuthServiceDep, context: RequestCtx
) -> AcceptedResponse:
    await service.request_password_reset(data.email, context)
    return AcceptedResponse(
        detail="If an account exists for that address, a reset link is on its way."
    )


@router.post(
    "/reset-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Redeem a reset link",
    description="Single use. Succeeding also signs out every existing session.",
)
async def reset_password(
    data: ResetPasswordRequest, service: AuthServiceDep, context: RequestCtx
) -> None:
    await service.reset_password(token=data.token, new_password=data.new_password, context=context)


@router.post(
    "/change-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Change your own password",
    description="Signs out every other session, including the caller's.",
)
async def change_password(
    data: ChangePasswordRequest,
    service: AuthServiceDep,
    context: RequestCtx,
    user: CurrentUserDep,
) -> None:
    await service.change_password(user=user, data=data, context=context)


@router.get(
    "/me",
    response_model=CurrentUser,
    summary="The authenticated user",
    description=(
        "Includes the resolved permission set, so the frontend gates controls on "
        "capabilities instead of re-implementing the role matrix in TypeScript."
    ),
)
async def me(user: CurrentUserDep) -> CurrentUser:
    return UserService.to_current_user(user)


@router.get(
    "/sessions",
    response_model=list[SessionSummary],
    summary="Active sessions",
    description=(
        "One entry per live token family, newest first, with the caller's own "
        "marked. An unrecognised row is how someone discovers a compromise."
    ),
)
async def list_sessions(
    service: AuthServiceDep, user: CurrentUserDep, claims: AccessClaimsDep
) -> list[SessionSummary]:
    return await service.list_sessions(user_id=user.id, current_family_id=claims.fam)


@router.delete(
    "/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke a session",
    description=(
        "Revokes the whole rotation family, not just the row named — otherwise "
        "the chain stays resumable from an older token."
    ),
)
async def revoke_session(
    session_id: uuid.UUID,
    service: AuthServiceDep,
    user: CurrentUserDep,
    context: RequestCtx,
) -> None:
    await service.revoke_session(user_id=user.id, session_id=session_id, context=context)

"""Authentication wire schemas.

The password policy lives here, once, and is mirrored by the Zod schema in
``apps/web/src/features/auth/schemas.ts``. It follows NIST SP 800-63B: length
and a blocklist, no composition rules. Forcing a digit and a symbol pushes people
towards ``Password1!``, which is both harder to remember and easier to guess than
a long passphrase.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Final

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from app.core.security import MAX_PASSWORD_LENGTH, MIN_PASSWORD_LENGTH
from app.schemas.user import UserPublic

#: A deliberately small blocklist of passwords that meet the length rule but are
#: the first things any credential-stuffing list tries. A production deployment
#: would check against a breach corpus; this covers the obvious cases without
#: adding a dependency or a network call to the signup path.
_BLOCKED_PASSWORDS: Final[frozenset[str]] = frozenset(
    {
        "password1234",
        "passwordpassword",
        "123456789012",
        "qwertyuiop123",
        "iloveyou1234",
        "administrator",
        "letmeinplease",
        "welcome123456",
        "salience12345",
        "changeme1234",
    }
)

#: Below this many distinct characters, a long password is a repeating pattern
#: ("abababababab") and carries far less entropy than its length suggests.
MIN_DISTINCT_CHARACTERS: Final[int] = 5

#: Shortest email local-part worth checking for inside a password. Below this,
#: substring matches are coincidental rather than meaningful.
MIN_LOCAL_PART_TO_MATCH: Final[int] = 4

Password = Annotated[
    str,
    Field(
        min_length=MIN_PASSWORD_LENGTH,
        max_length=MAX_PASSWORD_LENGTH,
        description=f"At least {MIN_PASSWORD_LENGTH} characters. Length beats complexity.",
    ),
]


def _validate_password_strength(value: str) -> str:
    if value.strip() != value:
        raise ValueError("Password must not start or end with whitespace.")
    if not value.strip():
        raise ValueError("Password must not be blank.")
    if value.lower() in _BLOCKED_PASSWORDS:
        raise ValueError("That password is too common. Choose something less predictable.")
    if len(set(value)) < MIN_DISTINCT_CHARACTERS:
        raise ValueError("Password must not be a short repeating pattern.")
    return value


class RegisterRequest(BaseModel):
    """Self-service signup. The role is never client-supplied."""

    model_config = ConfigDict(str_strip_whitespace=True)

    email: EmailStr
    full_name: str = Field(min_length=1, max_length=120)
    password: Password

    _check_password = field_validator("password")(_validate_password_strength)

    @model_validator(mode="after")
    def _password_is_not_the_email(self) -> RegisterRequest:
        local_part = self.email.split("@", 1)[0].lower()
        if len(local_part) >= MIN_LOCAL_PART_TO_MATCH and local_part in self.password.lower():
            raise ValueError("Password must not contain your email address.")
        return self


class LoginRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    email: EmailStr
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)

    #: Extends the refresh token's lifetime only. The access token is always
    #: short-lived, so "remember me" never widens the blast radius of a leak.
    remember_me: bool = False


class TokenPair(BaseModel):
    """Issued on login and on every refresh."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"  # noqa: S105 - an OAuth scheme name, not a credential
    expires_in: int = Field(description="Access token lifetime in seconds")


class LoginResponse(TokenPair):
    user: UserPublic


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=1)


class LogoutRequest(BaseModel):
    """Logout is idempotent: an absent or unknown token still returns 204."""

    refresh_token: str | None = None

    #: Revoke every session rather than only this one.
    all_sessions: bool = False


class ForgotPasswordRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=1)
    new_password: Password

    _check_password = field_validator("new_password")(_validate_password_strength)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)
    new_password: Password

    _check_password = field_validator("new_password")(_validate_password_strength)

    @model_validator(mode="after")
    def _new_password_differs(self) -> ChangePasswordRequest:
        if self.current_password == self.new_password:
            raise ValueError("The new password must be different from the current one.")
        return self


class SessionSummary(BaseModel):
    """One active refresh-token family, as shown on the account screen.

    Surfacing these is what makes the token-family design useful to the person
    it protects: an unrecognised row is how someone discovers a compromise.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime
    last_used_at: datetime | None
    expires_at: datetime
    user_agent: str | None
    ip_address: str | None
    is_current: bool = False


class AcceptedResponse(BaseModel):
    """Returned by endpoints that must not reveal whether anything happened.

    ``/auth/forgot-password`` answers this identically for a known and an unknown
    address; anything else turns the endpoint into an account-existence oracle.
    """

    detail: str

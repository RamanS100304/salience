"""Password hashing and token issuance.

Three distinct kinds of secret live here, and they are deliberately not the same
mechanism:

* **Passwords** — Argon2id digests. Slow by design, salted per user, and
  parameterised so the cost can be raised later without invalidating anything.
* **Access tokens** — signed JWTs. Stateless and short-lived, so a request can be
  authorised without touching the database.
* **Refresh and reset tokens** — opaque random strings, stored only as SHA-256
  digests. Not JWTs, because these *must* be revocable, and a stateless token
  cannot be revoked. Since they are already a database lookup, signing them
  would add cost without adding anything.

Nothing here reads configuration at import time; every function takes what it
needs, which keeps the module testable without an environment.
"""

from __future__ import annotations

import contextlib
import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Final, Literal

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from pydantic import BaseModel, Field

from app.core.exceptions import AuthenticationError, TokenExpiredError
from app.core.permissions import Role

# ---------------------------------------------------------------- passwords --

#: OWASP's recommended Argon2id parameters (19 MiB, 2 iterations, 1 lane).
#: Roughly 50 ms per hash on a laptop: slow enough to make offline cracking
#: expensive, fast enough that a login does not feel sluggish.
_hasher: Final[PasswordHasher] = PasswordHasher(
    time_cost=2,
    memory_cost=19_456,
    parallelism=1,
    hash_len=32,
    salt_len=16,
)

#: Verified against when no user matches, so that a request for an unknown email
#: costs the same as one for a known email. Without this, response time alone
#: tells an attacker which addresses are registered.
_DUMMY_HASH: Final[str] = _hasher.hash("timing-equalisation-placeholder")

MIN_PASSWORD_LENGTH: Final[int] = 12
MAX_PASSWORD_LENGTH: Final[int] = 128


def hash_password(plain_password: str) -> str:
    """Return an Argon2id digest, with parameters embedded in the string."""
    return _hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Check a password against its digest, returning False rather than raising."""
    try:
        return _hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def verify_dummy_password() -> None:
    """Burn the same time a real verification would.

    Called on the "no such user" path so that account enumeration by timing is
    not possible. The result is discarded; the elapsed time is the point.
    """
    with contextlib.suppress(VerifyMismatchError, VerificationError, InvalidHashError):
        _hasher.verify(_DUMMY_HASH, "timing-equalisation-placeholder-wrong")


def password_needs_rehash(password_hash: str) -> bool:
    """Whether a stored digest was made with weaker parameters than current.

    Checked on every successful login. Raising the cost later then upgrades the
    whole user base transparently, one login at a time, with no migration and no
    forced password reset.
    """
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


# ------------------------------------------------------------ opaque tokens --


def generate_opaque_token(byte_length: int = 32) -> str:
    """Return a URL-safe random token. 32 bytes is 256 bits of entropy."""
    return secrets.token_urlsafe(byte_length)


def hash_opaque_token(token: str) -> str:
    """Return the SHA-256 hex digest stored in place of the token itself.

    A plain fast hash rather than Argon2 on purpose: the input is already 256
    bits of uniform randomness, so there is no dictionary to attack and nothing
    for a slow KDF to defend against. Argon2 here would only make every refresh
    request slower.
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def tokens_match(presented: str, stored_hash: str) -> bool:
    """Constant-time comparison of a presented token against a stored digest."""
    return secrets.compare_digest(hash_opaque_token(presented), stored_hash)


# --------------------------------------------------------------------- JWT ---

JWT_ISSUER: Final[str] = "salience"
JWT_AUDIENCE: Final[str] = "salience-api"
TokenType = Literal["access"]


class AccessTokenClaims(BaseModel):
    """The decoded, validated payload of an access token.

    Returning a typed model rather than a dict means a claim rename is a compile
    error in every consumer, and a malformed token fails in one place.
    """

    sub: uuid.UUID = Field(description="User id")
    role: Role
    fam: uuid.UUID = Field(description="Refresh-token family this access token belongs to")
    jti: uuid.UUID = Field(description="Unique token id")
    typ: TokenType
    iat: datetime
    exp: datetime


def create_access_token(
    *,
    user_id: uuid.UUID,
    role: Role,
    family_id: uuid.UUID,
    secret_key: str,
    algorithm: str,
    expires_minutes: int,
) -> str:
    """Issue a short-lived, signed access token.

    ``iss`` and ``aud`` are set and verified on decode: without an audience
    check, a token minted for another service that happens to share this secret
    would be accepted here.

    The refresh-token family travels in ``fam`` so that a request can tell which
    session it belongs to without the browser ever presenting a refresh token —
    which is what lets the account screen mark "this device" correctly.
    """
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role.value,
        "fam": str(family_id),
        "jti": str(uuid.uuid4()),
        "typ": "access",
        "iat": now,
        "nbf": now,
        "exp": now + timedelta(minutes=expires_minutes),
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
    }
    return jwt.encode(payload, secret_key, algorithm=algorithm)


def decode_access_token(token: str, *, secret_key: str, algorithm: str) -> AccessTokenClaims:
    """Validate a token and return its claims.

    Raises ``TokenExpiredError`` for the expiry case specifically, because the
    BFF branches on it: an expired token triggers a silent refresh, while any
    other failure means sign out.
    """
    try:
        payload = jwt.decode(
            token,
            secret_key,
            algorithms=[algorithm],
            audience=JWT_AUDIENCE,
            issuer=JWT_ISSUER,
            options={"require": ["exp", "iat", "sub", "jti", "fam"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise TokenExpiredError("The access token has expired.") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("The access token is invalid.") from exc

    if payload.get("typ") != "access":
        raise AuthenticationError("Wrong token type for this endpoint.")

    try:
        return AccessTokenClaims.model_validate(payload)
    except ValueError as exc:
        raise AuthenticationError("The access token payload is malformed.") from exc


# ------------------------------------------------------------------ expiry ---


def refresh_token_expiry(*, days: int) -> datetime:
    return datetime.now(UTC) + timedelta(days=days)


def reset_token_expiry(*, minutes: int) -> datetime:
    return datetime.now(UTC) + timedelta(minutes=minutes)

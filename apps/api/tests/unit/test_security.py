"""Password hashing and token primitives."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.exceptions import AuthenticationError, TokenExpiredError
from app.core.permissions import Role
from app.core.security import (
    JWT_AUDIENCE,
    JWT_ISSUER,
    create_access_token,
    decode_access_token,
    generate_opaque_token,
    hash_opaque_token,
    hash_password,
    password_needs_rehash,
    tokens_match,
    verify_password,
)

SECRET = "unit-test-secret-value-long-enough-to-be-realistic"
ALGORITHM = "HS256"


class TestPasswordHashing:
    def test_hash_is_argon2id(self) -> None:
        assert hash_password("correct-horse-battery").startswith("$argon2id$")

    def test_verification_round_trip(self) -> None:
        digest = hash_password("correct-horse-battery")
        assert verify_password("correct-horse-battery", digest)
        assert not verify_password("correct-horse-batteru", digest)

    def test_same_password_hashes_differently(self) -> None:
        """Per-password salt: identical passwords must not share a digest."""
        assert hash_password("same-password-twice") != hash_password("same-password-twice")

    def test_verification_of_a_corrupt_digest_returns_false(self) -> None:
        """A malformed stored hash is a failed login, never a 500."""
        assert not verify_password("anything", "not-a-real-hash")

    def test_current_parameters_do_not_need_rehashing(self) -> None:
        assert not password_needs_rehash(hash_password("correct-horse-battery"))

    def test_unparseable_hash_is_flagged_for_rehash(self) -> None:
        assert password_needs_rehash("$2b$12$legacy-bcrypt-digest")


class TestOpaqueTokens:
    def test_tokens_are_unique(self) -> None:
        assert len({generate_opaque_token() for _ in range(1000)}) == 1000

    def test_hash_is_stable_and_hex(self) -> None:
        token = generate_opaque_token()
        digest = hash_opaque_token(token)
        assert digest == hash_opaque_token(token)
        assert len(digest) == 64
        int(digest, 16)

    def test_hash_does_not_reveal_the_token(self) -> None:
        token = generate_opaque_token()
        assert token not in hash_opaque_token(token)

    def test_comparison(self) -> None:
        token = generate_opaque_token()
        assert tokens_match(token, hash_opaque_token(token))
        assert not tokens_match(generate_opaque_token(), hash_opaque_token(token))


class TestAccessTokens:
    def _make(self, **overrides: object) -> str:
        kwargs = {
            "user_id": uuid.uuid4(),
            "role": Role.RESEARCHER,
            "family_id": uuid.uuid4(),
            "secret_key": SECRET,
            "algorithm": ALGORITHM,
            "expires_minutes": 15,
        }
        kwargs.update(overrides)
        return create_access_token(**kwargs)  # type: ignore[arg-type]

    def test_round_trip_preserves_claims(self) -> None:
        user_id, family_id = uuid.uuid4(), uuid.uuid4()
        token = self._make(user_id=user_id, family_id=family_id, role=Role.ADMIN)
        claims = decode_access_token(token, secret_key=SECRET, algorithm=ALGORITHM)

        assert claims.sub == user_id
        assert claims.fam == family_id
        assert claims.role is Role.ADMIN
        assert claims.typ == "access"

    def test_each_token_has_a_distinct_id(self) -> None:
        a = decode_access_token(self._make(), secret_key=SECRET, algorithm=ALGORITHM)
        b = decode_access_token(self._make(), secret_key=SECRET, algorithm=ALGORITHM)
        assert a.jti != b.jti

    def test_a_different_secret_is_rejected(self) -> None:
        with pytest.raises(AuthenticationError):
            decode_access_token(self._make(), secret_key="a-different-secret", algorithm=ALGORITHM)

    def test_tampering_is_rejected(self) -> None:
        header, payload, signature = self._make().split(".")
        with pytest.raises(AuthenticationError):
            decode_access_token(
                f"{header}.{payload}x.{signature}", secret_key=SECRET, algorithm=ALGORITHM
            )

    def test_expired_token_raises_the_expiry_error_specifically(self) -> None:
        """The BFF refreshes on TOKEN_EXPIRED and signs out on anything else."""
        past = datetime.now(UTC) - timedelta(hours=2)
        token = jwt.encode(
            {
                "sub": str(uuid.uuid4()),
                "role": Role.RESEARCHER.value,
                "fam": str(uuid.uuid4()),
                "jti": str(uuid.uuid4()),
                "typ": "access",
                "iat": past,
                "exp": past + timedelta(minutes=15),
                "iss": JWT_ISSUER,
                "aud": JWT_AUDIENCE,
            },
            SECRET,
            algorithm=ALGORITHM,
        )
        with pytest.raises(TokenExpiredError) as caught:
            decode_access_token(token, secret_key=SECRET, algorithm=ALGORITHM)
        assert caught.value.code == "TOKEN_EXPIRED"

    def test_a_token_for_another_audience_is_rejected(self) -> None:
        token = jwt.encode(
            {
                "sub": str(uuid.uuid4()),
                "role": Role.ADMIN.value,
                "fam": str(uuid.uuid4()),
                "jti": str(uuid.uuid4()),
                "typ": "access",
                "iat": datetime.now(UTC),
                "exp": datetime.now(UTC) + timedelta(minutes=15),
                "iss": JWT_ISSUER,
                "aud": "some-other-service",
            },
            SECRET,
            algorithm=ALGORITHM,
        )
        with pytest.raises(AuthenticationError):
            decode_access_token(token, secret_key=SECRET, algorithm=ALGORITHM)

    def test_an_unsigned_token_is_rejected(self) -> None:
        """Guards against the classic alg=none downgrade."""
        token = jwt.encode({"sub": str(uuid.uuid4())}, key="", algorithm="none")
        with pytest.raises(AuthenticationError):
            decode_access_token(token, secret_key=SECRET, algorithm=ALGORITHM)

from datetime import UTC, datetime, timedelta

import jwt
import pytest

from dataguard.domain.user import ANALYST, User
from dataguard.services.security.tokens import (
    MIN_SECRET_LENGTH,
    InsecureSecretError,
    InvalidTokenError,
    TokenService,
    resolve_secret,
)

SECRET = "x" * MIN_SECRET_LENGTH
USER = User("1", "ann", ANALYST, True, datetime(2026, 1, 1, tzinfo=UTC))


def test_a_token_is_read_back():
    tokens = TokenService(SECRET, 30)

    assert tokens.read(tokens.create(USER)) == "ann"


def test_an_expired_token_is_refused():
    tokens = TokenService(SECRET, 30)
    token = tokens.create(USER, now=datetime.now(UTC) - timedelta(minutes=30, seconds=1))

    with pytest.raises(InvalidTokenError, match="expired"):
        tokens.read(token)


def test_a_token_without_an_expiry_is_refused():
    token = jwt.encode({"sub": "ann", "iat": datetime.now(UTC)}, SECRET, algorithm="HS256")

    with pytest.raises(InvalidTokenError, match="exp"):
        TokenService(SECRET, 30).read(token)


def test_a_token_with_alg_none_is_refused():
    token = jwt.encode({"sub": "ann"}, None, algorithm="none")

    with pytest.raises(InvalidTokenError):
        TokenService(SECRET, 30).read(token)


def test_a_good_secret_is_kept():
    assert resolve_secret(SECRET, allow_insecure=False) == SECRET


@pytest.mark.parametrize("secret", [None, "", "replace-me", "x" * (MIN_SECRET_LENGTH - 1)])
def test_a_missing_or_weak_secret_stops_the_start(secret):
    with pytest.raises(InsecureSecretError, match="DATAGUARD_INSECURE_DEV_SECRET"):
        resolve_secret(secret, allow_insecure=False)


def test_the_development_flag_gives_a_random_secret():
    first = resolve_secret(None, allow_insecure=True)

    assert len(first) >= MIN_SECRET_LENGTH
    assert first != resolve_secret(None, allow_insecure=True)

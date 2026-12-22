"""Login tokens: JSON Web Tokens signed with HS256.

A token has three parts separated by dots, each base64url-encoded:

1. the header: ``{"alg": "HS256", "typ": "JWT"}``;
2. the payload (the claims): who the user is (``sub``), when the token was made (``iat``)
   and when it stops being valid (``exp``);
3. the signature: HMAC-SHA256 of the first two parts with the server's secret.

Anyone can read the payload, but only the server can make a valid signature, so a changed
payload is detected. Only HS256 is accepted, so a token that says ``"alg": "none"`` (no
signature) is refused.
"""

import logging
import secrets
from datetime import UTC, datetime, timedelta

import jwt

from dataguard.domain.user import User

ALGORITHM = "HS256"
MIN_SECRET_LENGTH = 32
WEAK_SECRETS = frozenset({"replace-me", "change-me", "changeme", "secret", "dev", "test"})

logger = logging.getLogger(__name__)


class InvalidTokenError(ValueError):
    """The token is missing, expired, changed or signed with another key or algorithm."""


class InsecureSecretError(RuntimeError):
    """The signing secret is missing or too easy to guess."""


def resolve_secret(secret: str | None, allow_insecure: bool) -> str:
    """Return the secret that signs tokens, or refuse to start.

    A missing, default or short secret stops the start-up, unless the development flag
    ``DATAGUARD_INSECURE_DEV_SECRET`` is set. Then a random secret is made for this run only,
    so tokens stop working when the API restarts.
    """
    if secret and secret not in WEAK_SECRETS and len(secret) >= MIN_SECRET_LENGTH:
        return secret
    if not allow_insecure:
        raise InsecureSecretError(
            "DATAGUARD_JWT_SECRET is missing, a default value or shorter than "
            f"{MIN_SECRET_LENGTH} characters. Set a long random secret, or set "
            "DATAGUARD_INSECURE_DEV_SECRET=true for local development only."
        )
    logger.warning("Development mode: tokens are signed with a random secret for this run only")
    return secrets.token_urlsafe(MIN_SECRET_LENGTH)


class TokenService:
    """Makes and reads login tokens."""

    def __init__(self, secret: str, minutes: int) -> None:
        """Keep the secret and how long a token is valid."""
        self._secret = secret
        self._lifetime = timedelta(minutes=minutes)

    def create(self, user: User, now: datetime | None = None) -> str:
        """Make a signed token for a user."""
        issued = now or datetime.now(UTC)
        claims = {
            "sub": user.username,
            "role": user.role,
            "iat": issued,
            "exp": issued + self._lifetime,
        }
        return jwt.encode(claims, self._secret, algorithm=ALGORITHM)

    def read(self, token: str) -> str:
        """Check the signature and the expiry, and return the user name.

        The role in the token is only informative: the role is always read again from the
        database, so a changed role or a deactivated user takes effect at once.
        """
        try:
            claims = jwt.decode(
                token,
                self._secret,
                algorithms=[ALGORITHM],
                options={"require": ["sub", "iat", "exp"]},
            )
        except jwt.PyJWTError as error:
            raise InvalidTokenError(f"The token is not valid: {error}") from error
        return str(claims["sub"])

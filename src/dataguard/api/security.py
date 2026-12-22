"""The one place where the API checks who is calling and what they may do.

Every endpoint except ``/health`` and ``/auth/token`` declares the action it needs with one
of the types below, for example ``user: Analyst``. The dependency then:

1. reads the bearer token from the ``Authorization`` header (401 when it is missing);
2. checks its signature and expiry (401 when it is wrong);
3. loads the user from the database (401 when unknown or deactivated);
4. looks the action up in the access matrix (403 when the role may not do it).
"""

from collections.abc import Callable
from typing import Annotated, cast

from fastapi import Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordBearer

from dataguard.domain.user import User
from dataguard.services.security.permissions import (
    CHANGE_ONTOLOGY,
    MANAGE_USERS,
    READ,
    WORK_WITH_DATA,
    is_allowed,
)
from dataguard.services.security.tokens import InvalidTokenError, TokenService
from dataguard.services.security.users import UserNotFoundError, UserService

_bearer = OAuth2PasswordBearer(tokenUrl="/auth/token", auto_error=False)


def _not_logged_in(detail: str) -> HTTPException:
    return HTTPException(401, detail, headers={"WWW-Authenticate": "Bearer"})


def current_user(request: Request, token: Annotated[str | None, Depends(_bearer)]) -> User:
    """Return the active user that the token belongs to."""
    if token is None:
        raise _not_logged_in("Not logged in")
    tokens = cast(TokenService, request.app.state.token_service)
    users = cast(UserService, request.app.state.user_service)
    try:
        user = users.get(tokens.read(token))
    except (InvalidTokenError, UserNotFoundError) as error:
        raise _not_logged_in("The token is not valid") from error
    if not user.is_active:
        raise _not_logged_in("The user is deactivated")
    return user


def require(action: str) -> Callable[[User], User]:
    """Build the dependency that lets a user through only when their role allows ``action``."""

    def check(user: Annotated[User, Depends(current_user)]) -> User:
        if not is_allowed(user.role, action):
            raise HTTPException(403, f"The role '{user.role}' may not {action}")
        return user

    check.action = action  # type: ignore[attr-defined]  # read by the tests of the matrix
    return check


Admin = Annotated[User, Depends(require(MANAGE_USERS))]
Curator = Annotated[User, Depends(require(CHANGE_ONTOLOGY))]
Analyst = Annotated[User, Depends(require(WORK_WITH_DATA))]
Reader = Annotated[User, Depends(require(READ))]

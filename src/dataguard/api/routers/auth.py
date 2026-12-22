"""Login: exchange a user name and a password for a token (OAuth2 password flow)."""

from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel

from dataguard.api.security import Reader
from dataguard.services.security.permissions import allowed_actions
from dataguard.services.security.tokens import TokenService
from dataguard.services.security.users import UserService

router = APIRouter(prefix="/auth", tags=["auth"])


class TokenResponse(BaseModel):
    """The answer of a successful login."""

    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int


class MeResponse(BaseModel):
    """The logged-in user, with the actions that the access matrix gives their role."""

    username: str
    role: str
    actions: list[str]


@router.post("/token")
def log_in(
    request: Request, form: Annotated[OAuth2PasswordRequestForm, Depends()]
) -> TokenResponse:
    """Return a token for a right user name and password. The same answer for every failure."""
    users = cast(UserService, request.app.state.user_service)
    tokens = cast(TokenService, request.app.state.token_service)
    user = users.authenticate(form.username, form.password)
    if user is None:
        raise HTTPException(
            401, "Wrong user name or password", headers={"WWW-Authenticate": "Bearer"}
        )
    minutes = cast(int, request.app.state.token_minutes)
    return TokenResponse(access_token=tokens.create(user), expires_in_minutes=minutes)


@router.get("/me")
def read_me(user: Reader) -> MeResponse:
    """Show who is logged in, with their role and what it allows."""
    return MeResponse(username=user.username, role=user.role, actions=allowed_actions(user.role))

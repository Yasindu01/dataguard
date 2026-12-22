"""User management (Admin only)."""

from typing import Annotated, Literal

from fastapi import APIRouter, Body, Depends
from pydantic import BaseModel, Field

from dataguard.api.dependencies import get_user_service
from dataguard.api.security import Admin
from dataguard.domain.user import User
from dataguard.services.security.users import UserService

router = APIRouter(prefix="/users", tags=["users"])

Users = Annotated[UserService, Depends(get_user_service)]
Role = Literal["admin", "curator", "analyst", "viewer"]


class NewUser(BaseModel):
    """A user to create. The password is hashed at once and never stored in clear."""

    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=10, max_length=72, repr=False)
    role: Role


@router.get("")
def list_users(users: Users, admin: Admin) -> list[User]:
    """List every user."""
    return users.list_users()


@router.post("", status_code=201)
def create_user(users: Users, admin: Admin, new: NewUser) -> User:
    """Create a user with a role."""
    return users.create(new.username, new.password, new.role)


@router.put("/{username}/role")
def change_role(
    username: str, users: Users, admin: Admin, role: Annotated[Role, Body(embed=True)]
) -> User:
    """Give a user another role."""
    return users.change_role(username, role)


@router.post("/{username}/deactivate")
def deactivate_user(username: str, users: Users, admin: Admin) -> User:
    """Stop a user from logging in."""
    return users.deactivate(username)

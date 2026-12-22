"""User management: create, list, change role, deactivate, and log in."""

import re
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

from dataguard.domain.user import ADMIN, ROLES, User
from dataguard.repositories.user_repository import UserRepository
from dataguard.services.security.passwords import hash_password, verify_password

USERNAME = re.compile(r"[A-Za-z0-9_.-]{3,50}")
MIN_PASSWORD_LENGTH = 10
MAX_PASSWORD_BYTES = 72  # bcrypt ignores everything after 72 bytes

# Compared when the user does not exist, so that a wrong name takes as long as a wrong password.
_UNKNOWN_USER_HASH = hash_password("no user has this password")


class UserNotFoundError(LookupError):
    """No user has this name."""


class UserExistsError(ValueError):
    """The user name is taken."""


class InvalidUserError(ValueError):
    """A wrong user name, role or password."""


class LastAdminError(ValueError):
    """The change would leave no active Admin, so nobody could manage users any more."""


class UserService:
    """Manages users. Passwords are hashed with bcrypt and never stored or logged in clear."""

    def __init__(self, repository: UserRepository) -> None:
        """Keep the repository."""
        self._repository = repository

    def create(self, username: str, password: str, role: str) -> User:
        """Create an active user."""
        if not USERNAME.fullmatch(username):
            raise InvalidUserError("A user name has 3 to 50 letters, digits, '.', '_' or '-'")
        _check_role(role)
        _check_password(password)
        if self._repository.get_by_username(username) is not None:
            raise UserExistsError(f"The user name '{username}' is taken")
        user = User(uuid4().hex, username, role, True, datetime.now(UTC))
        self._repository.add(user, hash_password(password))
        return user

    def list_users(self) -> list[User]:
        """Every user, sorted by name."""
        return self._repository.list_all()

    def get(self, username: str) -> User:
        """One user, or ``UserNotFoundError``."""
        user = self._repository.get_by_username(username)
        if user is None:
            raise UserNotFoundError(f"No user '{username}'")
        return user

    def change_role(self, username: str, role: str) -> User:
        """Give a user another role."""
        _check_role(role)
        user = self.get(username)
        changed = replace(user, role=role)
        self._refuse_losing_the_last_admin(user, changed)
        self._repository.update(changed)
        return changed

    def deactivate(self, username: str) -> User:
        """Stop a user from logging in. The user is kept, for the history of their work."""
        user = self.get(username)
        changed = replace(user, is_active=False)
        self._refuse_losing_the_last_admin(user, changed)
        self._repository.update(changed)
        return changed

    def authenticate(self, username: str, password: str) -> User | None:
        """Return the user when the name and password are right and the user is active."""
        stored = self._repository.password_hash(username)
        if stored is None:
            verify_password(password, _UNKNOWN_USER_HASH)  # takes as long as a wrong password
            return None
        if not verify_password(password, stored):
            return None
        user = self._repository.get_by_username(username)
        return user if user is not None and user.is_active else None

    def bootstrap_admin(self, username: str | None, password: str | None) -> User | None:
        """Create the first Admin, but only when no user exists yet and both values are set."""
        if self._repository.count() > 0 or not username or not password:
            return None
        return self.create(username, password, ADMIN)

    def _refuse_losing_the_last_admin(self, before: User, after: User) -> None:
        was_admin = before.role == ADMIN and before.is_active
        stays_admin = after.role == ADMIN and after.is_active
        if was_admin and not stays_admin:
            admins = [u for u in self.list_users() if u.role == ADMIN and u.is_active]
            if len(admins) <= 1:
                raise LastAdminError("At least one active Admin must remain")


def _check_role(role: str) -> None:
    if role not in ROLES:
        raise InvalidUserError(f"Unknown role '{role}': use one of {', '.join(ROLES)}")


def _check_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise InvalidUserError(f"A password has at least {MIN_PASSWORD_LENGTH} characters")
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise InvalidUserError(f"A password has at most {MAX_PASSWORD_BYTES} bytes")
